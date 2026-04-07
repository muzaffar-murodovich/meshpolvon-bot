import logging
from datetime import datetime, timezone, timedelta
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest

import database as db
from config import CHANNEL_ID, MEMBERSHIP_DAYS

logger = logging.getLogger(__name__)

CACHE_TTL_MINUTES = 15


async def check_access(bot: Bot, user_id: int) -> bool:
    """
    Ruxsat berish mantiq:
    1. DB da bor + 7 kun o'tgan → ruxsat ✅
    2. DB da yo'q, lekin kanalda a'zo → DB ga qo'sh, ruxsat ✅
    3. DB da yo'q, kanalda ham yo'q → rad ❌
    Kanaldan chiqib ketsa ham DB da bo'lsa → ruxsat ✅
    """
    now = datetime.now(timezone.utc)

    # 1. Avval DB dan tekshir — kanaldan chiqib ketgan bo'lsa ham ishlaydi
    user = await db.get_user(user_id)
    if user and user["join_date"]:
        result = _has_enough_days(user["join_date"], now)
        logger.info(f"[{user_id}] DB da bor, join_date={user['join_date']}, result={result}")
        return result

    # 2. DB da yo'q — Telegram API dan tekshir
    # Kesh ishlatamiz — API ga keraksiz murojaat qilmaslik uchun
    cached = await db.get_membership_cache(user_id)
    if cached:
        age = now - cached["checked_at"].replace(tzinfo=timezone.utc)
        if age < timedelta(minutes=CACHE_TTL_MINUTES):
            logger.info(f"[{user_id}] kesh: is_member={cached['is_member']}")
            return False  # DB da yo'q + keshda ham yo'q = yangi odam

    try:
        member = await bot.get_chat_member(CHANNEL_ID, user_id)
        status = member.status
        logger.info(f"[{user_id}] Telegram status={status!r}")

        is_member = status in ("member", "administrator", "creator")
        await db.set_membership_cache(user_id, is_member, None)

        if is_member:
            # Kanalda a'zo, lekin DB da yo'q — qo'shamiz (8 kun oldin qo'shilgan deb)
            join_date = now - timedelta(days=8)
            await db.upsert_user(user_id, None, join_date)
            logger.info(f"[{user_id}] Yangi foydalanuvchi DB ga qo'shildi")
            return True

        return False

    except TelegramBadRequest as e:
        logger.warning(f"[{user_id}] TelegramBadRequest: {e}")
        return False
    except Exception as e:
        logger.error(f"[{user_id}] Xato: {e}")
        return False


def _has_enough_days(join_date: datetime | None, now: datetime) -> bool:
    if join_date is None:
        return False
    jd = join_date.replace(tzinfo=timezone.utc) if join_date.tzinfo is None else join_date
    return (now - jd).days >= MEMBERSHIP_DAYS