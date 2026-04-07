import asyncio
from aiogram import Bot
from aiogram.enums import ChatAction


async def keep_sending_action(bot: Bot, chat_id: int, action: ChatAction, stop_event: asyncio.Event):
    """
    stop_event to'xtatilgunga qadar har 4 sekundda ChatAction yuboradi.
    Ishlatish:
        stop = asyncio.Event()
        task = asyncio.create_task(keep_sending_action(bot, chat_id, ChatAction.UPLOAD_VIDEO, stop))
        # ... ish bajarilyapti ...
        stop.set()
        await task
    """
    while not stop_event.is_set():
        try:
            await bot.send_chat_action(chat_id, action)
        except Exception:
            pass
        try:
            await asyncio.wait_for(asyncio.shield(stop_event.wait()), timeout=4)
        except asyncio.TimeoutError:
            pass
