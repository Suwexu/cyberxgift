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
PORT = _int("PORT", 8000)
INITDATA_MAX_AGE = _int("INITDATA_MAX_AGE", 86400)  # сколько секунд initData считается свежей

# Путь к файлу SQLite. Нужен, только когда DATABASE_URL не задан.
# На Railway укажи путь внутри примонтированного тома, например /data/cyberxgift.db,
# иначе база лежит в контейнере и стирается при каждом деплое.
SQLITE_PATH = Path(os.getenv("SQLITE_PATH", BASE_DIR / "cyberxgift.db"))


def database_url() -> str:
    """Приводит DATABASE_URL Railway к виду, понятному SQLAlchemy + asyncpg."""
    from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

    raw = os.getenv("DATABASE_URL", "").strip()
    if not raw:
        return f"sqlite+aiosqlite:///{SQLITE_PATH}"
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
DB_IS_SQLITE = DATABASE_URL.startswith("sqlite")


# --- Проверка хранилища -----------------------------------------------------
# Файловая система контейнера на Railway обнуляется при каждом деплое. Если база
# и картинки лежат в ней, призы пропадают после каждого пуша. Проверяем это на
# старте и пишем в логи явным текстом, чтобы причина не искалась вслепую.

def storage_warnings() -> list[str]:
    """Возвращает список проблем с постоянным хранением. Пустой список — всё ок."""
    problems: list[str] = []

    if DB_IS_SQLITE:
        inside_repo = str(SQLITE_PATH).startswith(str(BASE_DIR))
        if inside_repo:
            problems.append(
                f"База данных — SQLite в файле {SQLITE_PATH}, он лежит внутри контейнера "
                "и стирается при каждом деплое. Подключи PostgreSQL и задай "
                "DATABASE_URL=${{Postgres.DATABASE_URL}} — либо примонтируй том и задай "
                "SQLITE_PATH=/data/cyberxgift.db."
            )

    uploads_inside_static = str(UPLOAD_DIR.resolve()).startswith(str(STATIC_DIR.resolve()))
    if uploads_inside_static and not os.path.ismount(UPLOAD_DIR):
        problems.append(
            f"Картинки сохраняются в {UPLOAD_DIR} — это папка контейнера, она тоже обнуляется "
            "при деплое. В Railway: Settings → Volumes → Add Volume, mount path "
            f"{UPLOAD_DIR}."
        )

    return problems


try:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass

for _problem in storage_warnings():
    print(f"[cyberxgift] ВНИМАНИЕ: {_problem}", flush=True)

if not storage_warnings():
    _kind = "SQLite на томе" if DB_IS_SQLITE else "PostgreSQL"
    print(f"[cyberxgift] Хранилище постоянное: {_kind}, картинки в {UPLOAD_DIR}", flush=True)
