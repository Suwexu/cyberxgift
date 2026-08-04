"""Проверка подписи Telegram WebApp initData и токены для входа в админку.

Здесь нет внешних зависимостей — этот модуль можно тестировать отдельно.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Optional
from urllib.parse import parse_qsl


class AuthError(Exception):
    """Некорректная или просроченная авторизация."""


# --------------------------------------------------------------------------
# Telegram WebApp initData
# --------------------------------------------------------------------------
def parse_init_data(init_data: str, bot_token: str, max_age: int = 86400) -> dict:
    """Проверяет подпись initData и возвращает разобранные поля.

    Алгоритм из документации Telegram:
      secret_key = HMAC_SHA256(key="WebAppData", msg=bot_token)
      hash = HMAC_SHA256(key=secret_key, msg=data_check_string)
    """
    if not init_data:
        raise AuthError("initData отсутствует")
    if not bot_token:
        raise AuthError("BOT_TOKEN не настроен на сервере")

    pairs = parse_qsl(init_data, keep_blank_values=True)
    data = dict(pairs)
    received_hash = data.pop("hash", "")
    if not received_hash:
        raise AuthError("В initData нет hash")

    check_string = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    calculated = hmac.new(secret_key, check_string.encode(), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(calculated, received_hash):
        raise AuthError("Подпись initData не совпала")

    auth_date = int(data.get("auth_date", "0") or 0)
    if max_age and auth_date and time.time() - auth_date > max_age:
        raise AuthError("Сессия устарела, перезапустите приложение")

    user_raw = data.get("user")
    if not user_raw:
        raise AuthError("В initData нет данных пользователя")
    try:
        data["user"] = json.loads(user_raw)
    except json.JSONDecodeError as exc:
        raise AuthError("Не удалось разобрать данные пользователя") from exc
    return data


# --------------------------------------------------------------------------
# Токен админки: base64(payload).base64(signature)
# --------------------------------------------------------------------------
def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64decode(raw: str) -> bytes:
    return base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))


def create_admin_token(subject: str, secret_key: str, ttl: int = 43200) -> str:
    payload = json.dumps({"sub": subject, "exp": int(time.time()) + ttl}, separators=(",", ":"))
    body = _b64encode(payload.encode())
    signature = hmac.new(secret_key.encode(), body.encode(), hashlib.sha256).digest()
    return f"{body}.{_b64encode(signature)}"


def verify_admin_token(token: str, secret_key: str) -> dict:
    try:
        body, signature = token.split(".", 1)
    except ValueError as exc:
        raise AuthError("Неверный формат токена") from exc

    expected = hmac.new(secret_key.encode(), body.encode(), hashlib.sha256).digest()
    try:
        given = _b64decode(signature)
    except Exception as exc:  # noqa: BLE001
        raise AuthError("Неверный токен") from exc
    if not hmac.compare_digest(expected, given):
        raise AuthError("Неверный токен")

    payload = json.loads(_b64decode(body))
    if payload.get("exp", 0) < time.time():
        raise AuthError("Токен истёк, войдите заново")
    return payload


def extract_bearer(header_value: Optional[str]) -> str:
    if not header_value:
        return ""
    if header_value.lower().startswith("bearer "):
        return header_value[7:].strip()
    return header_value.strip()
