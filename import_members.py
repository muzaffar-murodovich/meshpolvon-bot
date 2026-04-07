"""
Bir martalik script: kanal a'zolarini DB ga qo'shadi.
Ishlatish: python import_members.py
"""
import asyncio
import logging
from datetime import datetime, timezone, timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest

import database as db
from config import BOT_TOKEN, CHANNEL_ID

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
logger = logging.getLogger(__name__)

# Yangi a'zolar uchun: hozirdan 8 kun oldin qo'shilgan deb hisoblanadi
DEFAULT_JOIN_DATE = datetime.now(timezone.utc) - timedelta(days=8)


async def main():
    bot = Bot(token=BOT_TOKEN)
    await db.init_db()

    logger.info(f"Kanal a'zolari yuklanmoqda: {CHANNEL_ID}")

    added = 0
    skipped = 0

    try:
        # Telegram Bot API orqali kanal a'zolarini olish
        # get_chat_administrators — faqat adminlarni beradi
        # Oddiy a'zolarni olish uchun get_chat_members yo'q Bot API da
        # Shuning uchun adminlarni alohida, oddiy a'zolarni qo'lda qo'shish kerak

        # Adminlarni qo'shamiz
        admins = await bot.get_chat_administrators(CHANNEL_ID)
        for admin in admins:
            user = admin.user
            if user.is_bot:
                continue
            existing = await db.get_user(user.id)
            if not existing:
                await db.upsert_user(user.id, user.username, DEFAULT_JOIN_DATE)
                logger.info(f"Qo'shildi (admin): {user.id} @{user.username}")
                added += 1
            else:
                skipped += 1

        logger.info(f"Adminlar: {added} ta qo'shildi, {skipped} ta bor edi")
        logger.info(
            "ESLATMA: Telegram Bot API oddiy a'zolar ro'yxatini bermaydi.\n"
            "Oddiy a'zolar botga birinchi murojaat qilganda avtomatik qo'shiladi.\n"
            "Yoki quyidagi buyruq bilan qo'lda qo'shing:\n"
            "  python import_members.py --add USER_ID\n"
        )

    except TelegramBadRequest as e:
        logger.error(f"Xato: {e}")
    finally:
        await bot.session.close()


async def add_single_user(user_id: int):
    """Bitta foydalanuvchini qo'lda qo'shish."""
    bot = Bot(token=BOT_TOKEN)
    await db.init_db()
    try:
        await db.upsert_user(user_id, None, DEFAULT_JOIN_DATE)
        logger.info(f"Qo'shildi: {user_id}")
    finally:
        await bot.session.close()


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "--add":
        asyncio.run(add_single_user(int(sys.argv[2])))
    else:
        asyncio.run(main())
