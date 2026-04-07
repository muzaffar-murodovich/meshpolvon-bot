# meshpolvon-bot

Telegram bot (aiogram 3.x) that does two things for members of a gated channel:
1. Converts PDF ↔ DOCX documents
2. Downloads media from Instagram, Twitter/X, and YouTube

User-facing strings are in **Uzbek** — keep them in Uzbek when editing.

## Stack

- **Python 3.10+** (uses `str | None` PEP 604 unions)
- **aiogram 3.13** with `MemoryStorage` FSM
- **PostgreSQL** via `asyncpg` (connection pool)
- **yt-dlp** for YouTube/Twitter downloads
- **instaloader** for Instagram (custom logic, not its built-in downloader)
- **pdf2docx** for PDF → DOCX
- **LibreOffice headless** (system binary) for DOCX → PDF
- Optional **local Telegram Bot API server** via [docker-compose.yml](docker-compose.yml) — needed for files >50 MB. Currently disabled (`base_url` is commented in [bot.py:37](bot.py#L37)).

## Layout

```
bot.py              # Entry point: dispatcher, routers, chat_member tracking
config.py           # Env-loaded settings (BOT_TOKEN, CHANNEL_ID, limits, paths)
database.py         # asyncpg pool + schema + CRUD for users / cache / membership
import_members.py   # One-shot script to seed admins as users
handlers/
  start.py          # /start command
  converter.py      # F.document → PDF↔DOCX
  downloader.py     # F.text URL → IG/Twitter/YouTube + yt:* callbacks
utils/
  membership.py     # check_access — gates every handler
  normalizer.py     # URL detection + canonical form per platform
  instagram.py      # instaloader-based post/reel/story/highlight downloader
  chat_action.py    # Background "uploading…" action loop
tgbot.service       # systemd unit (production deploy on /home/deploy/tgbot)
docker-compose.yml  # Local Telegram Bot API server (optional)
```

## Critical conventions

### Router order matters
[bot.py:52-54](bot.py#L52-L54) registers routers as `start → converter → downloader`. Converter handles `F.document`, downloader handles `F.text`, so they don't collide — but new routers should preserve this ordering and use specific filters.

### Every handler must call `check_access` first
[utils/membership.py](utils/membership.py) gates access. Logic:
1. If user is in `users` table with a `join_date` ≥ `MEMBERSHIP_DAYS` old → allow (works even if they left the channel).
2. Else check `membership_cache` (15 min TTL) to avoid hammering Telegram API.
3. Else hit `bot.get_chat_member(CHANNEL_ID, …)`. If member, insert with backdated `join_date = now - 8 days` and allow.

`MEMBERSHIP_DAYS = 0` currently (everyone with a join_date passes), but the gating-by-channel-membership requirement still applies.

When adding a new handler that does work for the user, the first lines must be:
```python
if not await check_access(bot, message.from_user.id):
    return
```

### Silent rejection
On failure (not a member, unsupported file, parse error, oversized file, etc.) handlers generally **stay silent** rather than replying with an error. See comments like `# Jim o'tamiz` ("we pass silently") in [handlers/converter.py:72](handlers/converter.py#L72) and [handlers/downloader.py:328](handlers/downloader.py#L328). Only reply with an error when the user clearly expects feedback (e.g. after clicking a YouTube quality button).

### File size limit
`MAX_FILE_SIZE = 50 MB` ([config.py:27](config.py#L27)) — Telegram Bot API limit. yt-dlp format selectors include `[filesize<50M]` and downloads are post-checked. To raise this, you must enable the local Bot API server in [docker-compose.yml](docker-compose.yml) AND uncomment `base_url=LOCAL_API_SERVER` in [bot.py:37](bot.py#L37).

### file_id caching
Successful downloads are cached in `cached_media` table by URL → Telegram `file_id`, so re-requests are instant and don't re-download. Cache key for YouTube includes quality: `f"{url}#{quality}"` ([handlers/downloader.py:228](handlers/downloader.py#L228)). Instagram caches only single-file posts, not carousels.

### Concurrency
A module-level `asyncio.Semaphore(MAX_CONCURRENT_DOWNLOADS)` ([handlers/downloader.py:25](handlers/downloader.py#L25)) caps simultaneous downloads. Wrap any new download work in `async with _semaphore:`.

### Long-running uploads need keep-alive
Use [utils/chat_action.py](utils/chat_action.py) `keep_sending_action` to keep the "uploading…" indicator alive while blocking work runs in an executor. Pattern: create `stop_event = asyncio.Event()`, spawn the task, run work in `try`, then `stop_event.set(); await action_task` in `finally`.

### Blocking work goes into executors
`yt_dlp`, `instaloader`, `pdf2docx`, and `subprocess.run(libreoffice…)` are all sync. Always wrap them with `asyncio.get_event_loop().run_in_executor(None, fn)`.

### Temp files
Everything writes to `TEMP_DIR = /tmp/tgbot` (created on import). Always clean up in a `finally` block — see existing handlers for the pattern.

## Database

Schema lives entirely in [database.py](database.py) `init_db()` (CREATE TABLE IF NOT EXISTS — no migrations framework). Three tables:
- `users` — user_id, username, join_date, first_seen
- `membership_cache` — short-lived Telegram API result cache
- `cached_media` — URL → file_id reuse

If you need to change a schema, either add a new `CREATE TABLE` statement or alter manually in psql; do not assume migration tooling exists.

## Environment

`.env` (gitignored) must define:
```
BOT_TOKEN=
CHANNEL_ID=-100…
CHANNEL_USERNAME=@…
DATABASE_URL=postgresql://user:pass@host/db
INSTAGRAM_USERNAME=        # optional, enables session-based IG access
INSTAGRAM_PASSWORD=        # optional fallback if no session file
TELEGRAM_API_ID=           # only for docker-compose local API
TELEGRAM_API_HASH=         # only for docker-compose local API
```

The Instagram session file is loaded by `instaloader` from its default location (`~/.config/instaloader/session-<username>`). Generate it once with `instaloader --login=<username>` outside the bot.

## Run / deploy

Local:
```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python bot.py
```

Seed admins into DB once:
```bash
python import_members.py
python import_members.py --add 123456789   # add a single user manually
```

Production: systemd unit at [tgbot.service](tgbot.service) — runs as user `deploy` from `/home/deploy/tgbot`, restarts on failure, logs to journal.

## When making changes

- Don't add docstrings/comments to code you didn't touch.
- Preserve Uzbek user-facing strings; new ones should also be Uzbek.
- Don't introduce error replies where the existing code stays silent — that's deliberate.
- New downloads must: go through the semaphore, run blocking calls in an executor, use `keep_sending_action`, clean up temp files in `finally`, and try the `cached_media` cache before downloading.
- New URL platforms: add detection to [utils/normalizer.py](utils/normalizer.py) (return canonical URL + platform name), then route in [handlers/downloader.py](handlers/downloader.py) `handle_text`.
- Schema changes: edit [database.py](database.py) `init_db()` and apply manually to existing DBs.
