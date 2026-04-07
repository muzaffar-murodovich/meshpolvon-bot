import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ChatMemberUpdated
from aiogram.filters.chat_member_updated import ChatMemberUpdatedFilter, JOIN_TRANSITION

from config import BOT_TOKEN, CHANNEL_ID, LOCAL_API_SERVER
import database as db
from handlers import start, converter, downloader

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def on_chat_member_updated(event: ChatMemberUpdated):
    """Kanalga yangi a'zo qo'shilganda join_date ni DB ga yozamiz."""
    if event.chat.id != CHANNEL_ID:
        return

    user = event.new_chat_member.user
    from datetime import datetime, timezone
    await db.upsert_user(user.id, user.username, datetime.now(timezone.utc))
    logger.info(f"New member: {user.id} (@{user.username})")


async def main():
    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        # base_url=LOCAL_API_SERVER,
    )
    dp = Dispatcher(storage=MemoryStorage())

    # DB ni ishga tushirish
    await db.init_db()

    # Kanalga yangi a'zo qo'shilishini kuzatish
    # Bot kanalda admin bo'lishi shart
    dp.chat_member.register(
        on_chat_member_updated,
        ChatMemberUpdatedFilter(JOIN_TRANSITION),
    )

    # Handlerlarni ulash (tartib muhim: start → converter → downloader)
    dp.include_router(start.router)
    dp.include_router(converter.router)
    dp.include_router(downloader.router)

    logger.info("Bot ishga tushdi")
    await dp.start_polling(bot, allowed_updates=["message", "callback_query", "chat_member"])


if __name__ == "__main__":
    asyncio.run(main())