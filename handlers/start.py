from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message):
    await message.reply(
        "Assalomu alaykum! Menga quyidagilarni yuboring:\n\n"
        "📄 PDF yoki DOCX fayl — boshqa formatga o'giriladi\n"
        "🔗 Instagram, Twitter/X yoki YouTube havolasi — yuklab beriladi"
    )
