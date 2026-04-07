import asyncio
import os
import subprocess
import tempfile
from pathlib import Path

from aiogram import Router, Bot, F
from aiogram.enums import ChatAction
from aiogram.types import Message, FSInputFile

from utils.membership import check_access
from utils.chat_action import keep_sending_action
from config import TEMP_DIR

router = Router()

os.makedirs(TEMP_DIR, exist_ok=True)


def _pdf_to_docx(pdf_path: str, docx_path: str) -> bool:
    try:
        from pdf2docx import Converter
        cv = Converter(pdf_path)
        cv.convert(docx_path)
        cv.close()
        return True
    except Exception:
        return False


def _docx_to_pdf(docx_path: str, pdf_path: str) -> bool:
    try:
        # LibreOffice headless orqali
        out_dir = str(Path(pdf_path).parent)
        result = subprocess.run(
            [
                "libreoffice", "--headless",
                "--convert-to", "pdf",
                "--outdir", out_dir,
                docx_path,
            ],
            capture_output=True,
            timeout=60,
        )
        # LibreOffice chiqargan fayl nomi: original_stem.pdf
        stem = Path(docx_path).stem
        generated = Path(out_dir) / f"{stem}.pdf"
        if generated.exists():
            generated.rename(pdf_path)
            return True
        return False
    except Exception:
        return False


@router.message(F.document)
async def handle_document(message: Message, bot: Bot):
    if not await check_access(bot, message.from_user.id):
        return

    doc = message.document
    mime = doc.mime_type or ""
    name = doc.file_name or ""

    is_pdf  = mime == "application/pdf" or name.lower().endswith(".pdf")
    is_docx = mime in (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/msword",
    ) or name.lower().endswith((".docx", ".doc"))

    if not (is_pdf or is_docx):
        return  # Boshqa fayl turlari — jim o'tamiz

    stop_event = asyncio.Event()
    action_task = asyncio.create_task(
        keep_sending_action(bot, message.chat.id, ChatAction.UPLOAD_DOCUMENT, stop_event)
    )

    in_path  = os.path.join(TEMP_DIR, f"{message.message_id}_in")
    out_path = os.path.join(TEMP_DIR, f"{message.message_id}_out")

    try:
        # Faylni yuklab olamiz
        tg_file = await bot.get_file(doc.file_id)
        await bot.download_file(tg_file.file_path, destination=in_path)

        if is_pdf:
            out_path += ".docx"
            success = await asyncio.get_event_loop().run_in_executor(
                None, _pdf_to_docx, in_path, out_path
            )
            out_name = Path(name).stem + ".docx" if name else "converted.docx"
        else:
            out_path += ".pdf"
            success = await asyncio.get_event_loop().run_in_executor(
                None, _docx_to_pdf, in_path, out_path
            )
            out_name = Path(name).stem + ".pdf" if name else "converted.pdf"

        if success and os.path.exists(out_path):
            await message.reply_document(FSInputFile(out_path, filename=out_name))
        # Muvaffaqiyatsiz bo'lsa — jim o'tamiz (ortiqcha xabar yo'q)

    finally:
        stop_event.set()
        await action_task
        # Temp fayllarni tozalash
        for p in (in_path, out_path):
            try:
                os.remove(p)
            except FileNotFoundError:
                pass
