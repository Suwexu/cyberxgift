"""Конфигурация приложения. Все значения берутся из переменных окружения."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", STATIC_DIR / "uploads"))


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


# --- Telegram ---
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
# Публичный адрес мини-приложения, например https://cyberxgift.ru
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip().rstrip("/")
# Секрет, которым Telegram подписывает вебхуки (любая случайная строка)
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "change-me-webhook-secret").strip()
USE_WEBHOOK = _bool("USE_WEBHOOK", True)

# --- Доступ ---
ADMIN_IDS = {
    int(x) for x in os.getenv("ADMIN_IDS", "").replace(";", ",").split(",") if x.strip().isdigit()
}
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "").strip()
SECRET_KEY = os.getenv("SECRET_KEY", "change-me-secret-key").strip()
ADMIN_TOKEN_TTL = _int("ADMIN_TOKEN_TTL", 60 * 60 * 12)  # 12 часов

# --- Правила игры (значения по умолчанию, меняются в админке) ---
DEFAULT_SPIN_COOLDOWN_HOURS = _int("SPIN_COOLDOWN_HOURS", 24)
DEFAULT_CLAIM_WINDOW_HOURS = _int("CLAIM_WINDOW_HOURS", 24)

# --- Прочее ---
PORT = _int("PORT", 8080)
INITDATA_MAX_AGE = _int("INITDATA_MAX_AGE", 86400)  # сколько секунд initData считается свежей


def database_url() -> str:
    """Приводит DATABASE_URL Railway к виду, понятному SQLAlchemy + asyncpg."""
    from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

    raw = os.getenv("DATABASE_URL", "").strip()
    if not raw:
        return "sqlite+aiosqlite:///./cyberxgift.db"
    if raw.startswith("postgres://"):
        raw = "postgresql://" + raw[len("postgres://"):]
    if raw.startswith("postgresql://"):
        raw = "postgresql+asyncpg://" + raw[len("postgresql://"):]
    if not raw.startswith("postgresql+asyncpg://"):
        return raw
    # asyncpg не понимает sslmode / channel_binding в query-строке — убираем их
    parts = urlsplit(raw)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k not in {"sslmode", "channel_binding"}]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


DATABASE_URL = database_url()
