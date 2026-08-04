"""Точка входа: один процесс отдаёт мини-приложение, API и вебхук бота."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from aiogram.types import Update
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config
from . import bot as bot_module
from .admin_api import router as admin_router
from .api import router as api_router
from .db import init_db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("cyberxgift")

WEBHOOK_PATH = "/telegram/webhook"
_polling_task: asyncio.Task | None = None


async def _setup_bot() -> None:
    """Настройка бота в фоне: медленный или недоступный Telegram не должен
    задерживать старт сервера, иначе healthcheck Railway не дождётся ответа."""
    global _polling_task

    if not (bot_module.bot and bot_module.dp):
        log.warning("BOT_TOKEN не задан — бот выключен, работает только веб-часть")
        return

    if config.USE_WEBHOOK and config.WEBAPP_URL:
        url = f"{config.WEBAPP_URL}{WEBHOOK_PATH}"
        for attempt in range(1, 6):
            try:
                await bot_module.bot.set_webhook(
                    url=url,
                    secret_token=config.WEBHOOK_SECRET,
                    drop_pending_updates=True,
                    allowed_updates=["message", "callback_query"],
                )
                log.info("Вебхук установлен: %s", url)
                return
            except Exception as exc:  # noqa: BLE001
                log.error("Попытка %s: вебхук не установлен (%s)", attempt, exc)
                await asyncio.sleep(5 * attempt)
        log.error("Вебхук так и не установился. Проверь BOT_TOKEN и WEBAPP_URL")
    else:
        try:
            await bot_module.bot.delete_webhook(drop_pending_updates=True)
            _polling_task = asyncio.create_task(bot_module.dp.start_polling(bot_module.bot))
            log.info("Бот запущен в режиме long polling")
        except Exception as exc:  # noqa: BLE001
            log.error("Не удалось запустить polling: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _polling_task

    # Сервер обязан подняться в любом случае — иначе healthcheck платформы
    # не увидит приложение и не покажет настоящую причину сбоя.
    try:
        await init_db()
        log.info("База данных готова")
    except Exception as exc:  # noqa: BLE001
        log.exception("БД недоступна: %s. Веб-часть поднимется, API будет отвечать ошибкой", exc)

    setup_task = asyncio.create_task(_setup_bot())

    try:
        yield
    finally:
        setup_task.cancel()
        if _polling_task:
            _polling_task.cancel()
            try:
                await _polling_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        if bot_module.bot:
            await bot_module.bot.session.close()
        log.info("Остановлено")


app = FastAPI(title="CYBER X GIFT", lifespan=lifespan, docs_url=None, redoc_url=None)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[config.WEBAPP_URL] if config.WEBAPP_URL else ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
app.include_router(admin_router)
app.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    # мини-приложение открывается внутри Telegram, поэтому фреймы разрешены
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.post(WEBHOOK_PATH, include_in_schema=False)
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> JSONResponse:
    if not bot_module.bot or not bot_module.dp:
        raise HTTPException(status_code=503, detail="Бот не настроен")
    if x_telegram_bot_api_secret_token != config.WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Неверный секрет вебхука")

    data = await request.json()
    update = Update.model_validate(data, context={"bot": bot_module.bot})
    await bot_module.dp.feed_update(bot_module.bot, update)
    return JSONResponse({"ok": True})


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(config.STATIC_DIR / "index.html")


@app.get("/admin", include_in_schema=False)
async def admin_page() -> FileResponse:
    return FileResponse(config.STATIC_DIR / "admin.html")


@app.get("/healthz", include_in_schema=False)
async def healthz() -> dict:
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=config.PORT, reload=False)
