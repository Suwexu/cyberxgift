"""Телеграм-бот: кнопка запуска мини-приложения и уведомления администраторам."""
from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)

from . import config

log = logging.getLogger(__name__)
router = Router()

bot: Bot | None = None
dp: Dispatcher | None = None

if config.BOT_TOKEN:
    bot = Bot(
        token=config.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(router)


def open_app_keyboard() -> InlineKeyboardMarkup:
    if not config.WEBAPP_URL:
        return InlineKeyboardMarkup(inline_keyboard=[])
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text="🎁 Открыть кейс",
                web_app=WebAppInfo(url=config.WEBAPP_URL),
            )
        ]]
    )


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    text = (
        "<b>CYBER X GIFT</b>\n\n"
        "Один бесплатный кейс каждые 24 часа.\n"
        "Приз падает в корзину — забери его в течение суток, иначе он сгорит.\n\n"
        "Жми кнопку ниже, чтобы крутить."
    )
    await message.answer(text, reply_markup=open_app_keyboard())


@router.message(Command("id"))
async def cmd_id(message: Message) -> None:
    await message.answer(f"Твой Telegram ID: <code>{message.from_user.id}</code>")


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "/start — открыть кейс\n"
        "/id — узнать свой Telegram ID\n"
        "/help — эта справка",
        reply_markup=open_app_keyboard(),
    )


@router.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    if message.from_user.id not in config.ADMIN_IDS:
        return
    await message.answer(f"Админ-панель: {config.WEBAPP_URL}/admin")


@router.message(F.text)
async def fallback(message: Message) -> None:
    await message.answer("Нажми кнопку, чтобы открыть кейс.", reply_markup=open_app_keyboard())


async def notify_admins(text: str) -> None:
    """Отправляет сообщение всем администраторам, ошибки не роняют запрос."""
    if not bot or not config.ADMIN_IDS:
        return
    for admin_id in config.ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text)
        except Exception as exc:  # noqa: BLE001
            log.warning("Не удалось уведомить админа %s: %s", admin_id, exc)


async def notify_user(user_id: int, text: str) -> None:
    if not bot:
        return
    try:
        await bot.send_message(user_id, text, reply_markup=open_app_keyboard())
    except Exception as exc:  # noqa: BLE001
        log.info("Не удалось написать пользователю %s: %s", user_id, exc)
