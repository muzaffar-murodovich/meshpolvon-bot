import os
from dotenv import load_dotenv

load_dotenv()

# Bot
BOT_TOKEN = os.getenv("BOT_TOKEN")

# Telegram channel (foydalanuvchilar a'zo bo'lishi kerak bo'lgan kanal)
CHANNEL_ID = int(os.getenv("CHANNEL_ID"))           # masalan: -1001234567890
CHANNEL_USERNAME = os.getenv("CHANNEL_USERNAME")    # masalan: @mening_kanalim

# Instagram (instaloader uchun)
INSTAGRAM_USERNAME = os.getenv("INSTAGRAM_USERNAME")
INSTAGRAM_PASSWORD = os.getenv("INSTAGRAM_PASSWORD")

# Database
DATABASE_URL = os.getenv("DATABASE_URL")  # masalan: postgresql://user:pass@localhost/dbname

# A'zo bo'lgandan necha kun keyin foydalana oladi
MEMBERSHIP_DAYS = 0

# Bir vaqtda nechta yuklab olish mumkin
MAX_CONCURRENT_DOWNLOADS = 2

# Maksimal fayl hajmi (bytes) — Telegram Bot API limiti 50MB
MAX_FILE_SIZE = 50 * 1024 * 1024

# Local Bot API Server manzili
LOCAL_API_SERVER = "http://localhost:8081"

# Temp fayllar uchun papka
TEMP_DIR = "/tmp/tgbot"