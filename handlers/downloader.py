import asyncio
import os
import glob

import yt_dlp
from aiogram import Router, Bot, F
from aiogram.enums import ChatAction
from aiogram.types import Message, FSInputFile, CallbackQuery, InlineKeyboardMarkup, InputMediaPhoto, InputMediaVideo
from aiogram.types import InlineKeyboardButton
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

import database as db
from utils.membership import check_access
from utils.normalizer import normalize_url, is_supported_url
from utils.chat_action import keep_sending_action
from utils.instagram import download_instagram
from config import TEMP_DIR, MAX_CONCURRENT_DOWNLOADS, MAX_FILE_SIZE

router = Router()
os.makedirs(TEMP_DIR, exist_ok=True)

# Parallel yuklab olishni cheklash
_semaphore = asyncio.Semaphore(MAX_CONCURRENT_DOWNLOADS)


class YoutubeState(StatesGroup):
    waiting_quality = State()


# ── YouTube sifat tanlash ──────────────────────────────────────────────────────

async def _send_youtube_quality_picker(message: Message, url: str, state: FSMContext):
    """YouTube uchun thumbnail + inline buttons yuboradi."""
    # Thumbnail URL ni olamiz
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True}) as ydl:
            info = await asyncio.get_event_loop().run_in_executor(
                None, lambda: ydl.extract_info(url, download=False)
            )
    except Exception:
        await message.reply("Video ma'lumotlarini olishda xatolik yuz berdi. Havola to'g'riligini tekshiring.")
        return

    thumb_url = info.get("thumbnail")
    title = info.get("title", "")

    buttons = [
        [
            InlineKeyboardButton(text="360p",  callback_data=f"yt:360:{url}"),
            InlineKeyboardButton(text="480p",  callback_data=f"yt:480:{url}"),
            InlineKeyboardButton(text="720p",  callback_data=f"yt:720:{url}"),
        ],
        [
            InlineKeyboardButton(text="1080p", callback_data=f"yt:1080:{url}"),
            InlineKeyboardButton(text="🎵 MP3", callback_data=f"yt:mp3:{url}"),
        ],
    ]
    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)

    if thumb_url:
        await message.reply_photo(
            thumb_url,
            caption="Video o'lchamini tanlang",
            reply_markup=keyboard,
        )
    else:
        await message.reply(
            "Video o'lchamini tanlang",
            reply_markup=keyboard,
        )


# ── Umumiy yuklab olish ────────────────────────────────────────────────────────

def _build_yt_opts(quality: str, out_template: str) -> dict:
    common = {
        "outtmpl": out_template,
        "quiet": True,
    }
    if quality == "mp3":
        return {
            **common,
            "format": "bestaudio/best",
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
        }
    height = int(quality)
    return {
        **common,
        "format": f"bestvideo[height<={height}][filesize<50M]+bestaudio/bestvideo[height<={height}]+bestaudio/bestvideo+bestaudio/best",
        "merge_output_format": "mp4",
    }


async def _download_media(url: str, platform: str, quality: str = "720") -> str | None:
    """
    Faylni yuklab oladi. Fayl yo'lini qaytaradi yoki None.
    quality: '360','480','720','1080','mp3'  (youtube uchun) | 'best' (boshqalar uchun)
    """
    out_template = os.path.join(TEMP_DIR, f"dl_{id(asyncio.current_task())}.%(ext)s")

    if platform == "youtube":
        opts = _build_yt_opts(quality, out_template)
    else:
        opts = {
            "format": "best[filesize<50M]/best",
            "outtmpl": out_template,
            "quiet": True,
        }

    def _run():
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])

    try:
        async with _semaphore:
            await asyncio.get_event_loop().run_in_executor(None, _run)
    except Exception:
        return None

    # Yuklab olingan faylni topamiz
    pattern = out_template.replace("%(ext)s", "*")
    files = glob.glob(pattern)
    if not files:
        return None

    filepath = files[0]
    if os.path.getsize(filepath) > MAX_FILE_SIZE:
        os.remove(filepath)
        return None

    return filepath


async def _send_instagram(bot: Bot, message: Message, url: str):
    """Instagram kontentni instaloader orqali yuklab yuboradi."""
    reply_msg_id = message.message_id

    # Keshda bormi?
    cached = await db.get_cached_media(url)
    if cached:
        file_id = cached["file_id"]
        await bot.send_chat_action(message.chat.id, ChatAction.UPLOAD_VIDEO)
        await _send_file_id(bot, message.chat.id, file_id, "instagram", "best", reply_to_message_id=reply_msg_id)
        return

    stop_event = asyncio.Event()
    action_task = asyncio.create_task(
        keep_sending_action(bot, message.chat.id, ChatAction.UPLOAD_VIDEO, stop_event)
    )

    files: list[str] = []
    try:
        async with _semaphore:
            files = await download_instagram(url)

        if not files:
            stop_event.set()
            await action_task
            await bot.send_message(message.chat.id, "Yuklab bo'lmadi. Havola to'g'riligini tekshiring.", reply_to_message_id=reply_msg_id)
            return

        # Hajmi katta fayllarni filtrlash
        files = [f for f in files if os.path.getsize(f) <= MAX_FILE_SIZE]
        if not files:
            stop_event.set()
            await action_task
            await bot.send_message(message.chat.id, "Fayl hajmi juda katta (50MB dan oshadi).", reply_to_message_id=reply_msg_id)
            return

        if len(files) == 1:
            sent = await _send_file(bot, message.chat.id, files[0], "best", reply_to_message_id=reply_msg_id)
            if sent:
                file_id = _extract_file_id(sent, "instagram", "best")
                if file_id:
                    await db.save_cached_media(url, file_id, "instagram")
        else:
            # Carousel — media group sifatida yuborish (max 10 ta)
            for i in range(0, len(files), 10):
                chunk = files[i:i + 10]
                media_group = []
                for filepath in chunk:
                    ext = os.path.splitext(filepath)[1].lower()
                    file = FSInputFile(filepath)
                    if ext in (".mp4", ".mkv", ".webm", ".mov"):
                        media_group.append(InputMediaVideo(media=file))
                    else:
                        media_group.append(InputMediaPhoto(media=file))
                await bot.send_media_group(message.chat.id, media_group, reply_to_message_id=reply_msg_id)

    finally:
        stop_event.set()
        await action_task
        for f in files:
            if os.path.exists(f):
                os.remove(f)
        # Temp papkani tozalash
        task_id = id(asyncio.current_task())
        target_dir = os.path.join(TEMP_DIR, f"ig_{task_id}")
        if os.path.isdir(target_dir):
            import shutil
            shutil.rmtree(target_dir, ignore_errors=True)


async def _send_from_cache_or_download(
    bot: Bot,
    message: Message,
    url: str,
    platform: str,
    quality: str = "best",
    reply_to: Message | None = None,
    delete_after: Message | None = None,
):
    """
    Keshdan yuboradi yoki yuklab oladi (youtube, twitter uchun).
    reply_to — javob beriladigan xabar (callback uchun)
    delete_after — yuborilgandan keyin o'chiriladigan xabar (sifat tanlash xabari)
    """
    target = reply_to or message
    reply_msg_id = target.message_id

    # Keshda bormi?
    cache_key = url if quality == "best" else f"{url}#{quality}"
    cached = await db.get_cached_media(cache_key)
    if cached:
        file_id = cached["file_id"]
        action = ChatAction.UPLOAD_VOICE if quality == "mp3" else ChatAction.UPLOAD_VIDEO
        await bot.send_chat_action(message.chat.id, action)
        await _send_file_id(bot, message.chat.id, file_id, platform, quality, reply_to_message_id=reply_msg_id)
        if delete_after:
            await delete_after.delete()
        return

    # Yuklab olamiz
    action = ChatAction.UPLOAD_VOICE if quality == "mp3" else ChatAction.UPLOAD_VIDEO
    stop_event = asyncio.Event()
    action_task = asyncio.create_task(
        keep_sending_action(bot, message.chat.id, action, stop_event)
    )

    filepath = None
    try:
        filepath = await _download_media(url, platform, quality)
        if not filepath:
            stop_event.set()
            await action_task
            await bot.send_message(message.chat.id, "Fayl hajmi juda katta yoki yuklab bo'lmadi.", reply_to_message_id=reply_msg_id)
            return

        # Foydalanuvchiga yuboramiz, qaytgan xabardan file_id olamiz
        sent = await _send_file(bot, message.chat.id, filepath, quality, reply_to_message_id=reply_msg_id)
        if sent:
            file_id = _extract_file_id(sent, platform, quality)
            await db.save_cached_media(cache_key, file_id, platform)

        if delete_after:
            await delete_after.delete()

    finally:
        stop_event.set()
        await action_task
        if filepath and os.path.exists(filepath):
            os.remove(filepath)


async def _send_file(bot: Bot, chat_id: int, filepath: str, quality: str, reply_to_message_id: int | None = None):
    """Faylni to'g'ridan-to'g'ri foydalanuvchiga yuboradi, yuborilgan xabarni qaytaradi."""
    file = FSInputFile(filepath)
    ext = os.path.splitext(filepath)[1].lower()

    if quality == "mp3" or ext == ".mp3":
        return await bot.send_audio(chat_id, file, reply_to_message_id=reply_to_message_id)
    elif ext in (".mp4", ".mkv", ".webm", ".mov"):
        return await bot.send_video(chat_id, file, reply_to_message_id=reply_to_message_id)
    elif ext in (".jpg", ".jpeg", ".png", ".webp"):
        return await bot.send_photo(chat_id, file, reply_to_message_id=reply_to_message_id)
    else:
        return await bot.send_document(chat_id, file, reply_to_message_id=reply_to_message_id)


def _extract_file_id(sent_message, platform: str, quality: str) -> str:
    if sent_message.video:
        return sent_message.video.file_id
    if sent_message.audio:
        return sent_message.audio.file_id
    if sent_message.photo:
        return sent_message.photo[-1].file_id
    if sent_message.document:
        return sent_message.document.file_id
    return ""


async def _send_file_id(bot: Bot, chat_id: int, file_id: str, platform: str, quality: str, reply_to_message_id: int | None = None):
    """file_id orqali foydalanuvchiga yuboradi."""
    try:
        await bot.send_video(chat_id, file_id, reply_to_message_id=reply_to_message_id)
        return
    except Exception:
        pass
    try:
        await bot.send_audio(chat_id, file_id, reply_to_message_id=reply_to_message_id)
        return
    except Exception:
        pass
    try:
        await bot.send_photo(chat_id, file_id, reply_to_message_id=reply_to_message_id)
        return
    except Exception:
        pass
    try:
        await bot.send_document(chat_id, file_id, reply_to_message_id=reply_to_message_id)
    except Exception:
        pass


# ── Handlers ───────────────────────────────────────────────────────────────────

@router.message(F.text)
async def handle_text(message: Message, bot: Bot, state: FSMContext):
    text = message.text.strip()

    if not is_supported_url(text):
        return  # Link emas — jim o'tamiz

    if not await check_access(bot, message.from_user.id):
        return

    url, platform = normalize_url(text)

    if platform == "youtube":
        stop_event = asyncio.Event()
        action_task = asyncio.create_task(
            keep_sending_action(bot, message.chat.id, ChatAction.TYPING, stop_event)
        )
        try:
            await _send_youtube_quality_picker(message, url, state)
        finally:
            stop_event.set()
            await action_task
    elif platform == "instagram":
        await _send_instagram(bot, message, url)
    else:
        await _send_from_cache_or_download(bot, message, url, platform)


@router.callback_query(F.data.startswith("yt:"))
async def handle_youtube_quality(callback: CallbackQuery, bot: Bot):
    if not await check_access(bot, callback.from_user.id):
        await callback.answer()
        return

    _, quality, url = callback.data.split(":", 2)
    await callback.answer()

    await _send_from_cache_or_download(
        bot,
        callback.message,
        url,
        "youtube",
        quality=quality,
        delete_after=callback.message,
    )