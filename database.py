import asyncpg
from datetime import datetime
from config import DATABASE_URL


_pool = None


async def get_pool():
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(DATABASE_URL, min_size=2, max_size=10)
    return _pool


async def init_db():
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id     BIGINT PRIMARY KEY,
                username    TEXT,
                join_date   TIMESTAMPTZ,          -- kanalga qo'shilgan sana
                first_seen  TIMESTAMPTZ DEFAULT NOW()
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS cached_media (
                id          SERIAL PRIMARY KEY,
                original_url TEXT UNIQUE NOT NULL,
                file_id     TEXT NOT NULL,
                platform    TEXT NOT NULL,         -- twitter, instagram, youtube
                cached_at   TIMESTAMPTZ DEFAULT NOW()
            )
        """)
        # membership_cache: Telegram API ga har so'rovda murojaat qilmaslik uchun
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS membership_cache (
                user_id     BIGINT PRIMARY KEY,
                is_member   BOOLEAN NOT NULL,
                join_date   TIMESTAMPTZ,
                checked_at  TIMESTAMPTZ DEFAULT NOW()
            )
        """)


# ── Users ──────────────────────────────────────────────────────────────────────

async def upsert_user(user_id: int, username: str | None, join_date: datetime | None):
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO users (user_id, username, join_date)
            VALUES ($1, $2, $3)
            ON CONFLICT (user_id) DO UPDATE
                SET username  = EXCLUDED.username,
                    join_date = COALESCE(users.join_date, EXCLUDED.join_date)
        """, user_id, username, join_date)


async def get_user(user_id: int):
    pool = await get_pool()
    async with pool.acquire() as conn:
        return await conn.fetchrow("SELECT * FROM users WHERE user_id = $1", user_id)


# ── Membership cache ───────────────────────────────────────────────────────────

async def get_membership_cache(user_id: int):
    pool = await get_pool()
    async with pool.acquire() as conn:
        return await conn.fetchrow(
            "SELECT * FROM membership_cache WHERE user_id = $1", user_id
        )


async def set_membership_cache(user_id: int, is_member: bool, join_date: datetime | None):
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO membership_cache (user_id, is_member, join_date, checked_at)
            VALUES ($1, $2, $3, NOW())
            ON CONFLICT (user_id) DO UPDATE
                SET is_member  = EXCLUDED.is_member,
                    join_date  = EXCLUDED.join_date,
                    checked_at = NOW()
        """, user_id, is_member, join_date)


# ── Cached media ───────────────────────────────────────────────────────────────

async def get_cached_media(original_url: str):
    pool = await get_pool()
    async with pool.acquire() as conn:
        return await conn.fetchrow(
            "SELECT * FROM cached_media WHERE original_url = $1", original_url
        )


async def save_cached_media(original_url: str, file_id: str, platform: str):
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO cached_media (original_url, file_id, platform)
            VALUES ($1, $2, $3)
            ON CONFLICT (original_url) DO UPDATE
                SET file_id = EXCLUDED.file_id
        """, original_url, file_id, platform)
