"""API админ-панели.

Войти можно двумя способами:
  1) открыть /admin внутри Telegram — тогда проверяется initData и ADMIN_IDS;
  2) открыть /admin в браузере и ввести ADMIN_PASSWORD — выдаётся токен на 12 часов.
"""
from __future__ import annotations

import re
import secrets
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import bot as bot_module
from . import config
from .db import Drop, Prize, Setting, User, get_session, utcnow
from .security import AuthError, create_admin_token, extract_bearer, parse_init_data, verify_admin_token

router = APIRouter(prefix="/api/admin", tags=["admin"])

ALLOWED_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024


# ---------------------------------------------------------------- схемы
class LoginRequest(BaseModel):
    password: str


class PrizeIn(BaseModel):
    title: str = Field(min_length=1, max_length=128)
    description: str = ""
    image_url: str = ""
    rarity: str = "common"
    weight: int = Field(default=100, ge=0, le=1_000_000)
    stock: Optional[int] = Field(default=None, ge=0)
    is_active: bool = True
    sort_order: int = 0


class SettingsIn(BaseModel):
    spin_cooldown_hours: int = Field(ge=1, le=8760)
    claim_window_hours: int = Field(ge=1, le=8760)
    app_title: str = Field(min_length=1, max_length=64)
    spin_enabled: bool = True


class NoteIn(BaseModel):
    note: str = ""


# ---------------------------------------------------------------- авторизация
async def require_admin(
    authorization: Optional[str] = Header(default=None),
    x_init_data: Optional[str] = Header(default=None, alias="X-Init-Data"),
) -> str:
    token = extract_bearer(authorization)
    if token:
        try:
            payload = verify_admin_token(token, config.SECRET_KEY)
            return str(payload.get("sub", "admin"))
        except AuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    if x_init_data:
        try:
            data = parse_init_data(x_init_data, config.BOT_TOKEN, config.INITDATA_MAX_AGE)
        except AuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        user_id = int(data["user"]["id"])
        if user_id not in config.ADMIN_IDS:
            raise HTTPException(status_code=403, detail="Нет доступа к админ-панели")
        return str(user_id)

    raise HTTPException(status_code=401, detail="Нужен вход в админ-панель")


@router.post("/login")
async def login(payload: LoginRequest) -> dict:
    if not config.ADMIN_PASSWORD:
        raise HTTPException(status_code=503, detail="ADMIN_PASSWORD не задан в переменных окружения")
    if not secrets.compare_digest(payload.password, config.ADMIN_PASSWORD):
        raise HTTPException(status_code=401, detail="Неверный пароль")
    return {
        "token": create_admin_token("password-admin", config.SECRET_KEY, config.ADMIN_TOKEN_TTL),
        "expires_in": config.ADMIN_TOKEN_TTL,
    }


# ---------------------------------------------------------------- сводка
@router.get("/overview")
async def overview(
    _: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    now = utcnow()
    day_ago = now - timedelta(hours=24)

    async def count(stmt) -> int:
        return int((await session.execute(stmt)).scalar_one() or 0)

    return {
        "users": await count(select(func.count(User.id))),
        "users_24h": await count(select(func.count(User.id)).where(User.created_at >= day_ago)),
        "spins": await count(select(func.count(Drop.id))),
        "spins_24h": await count(select(func.count(Drop.id)).where(Drop.created_at >= day_ago)),
        "pending_claims": await count(
            select(func.count(Drop.id)).where(Drop.claimed_at.isnot(None), Drop.fulfilled_at.is_(None))
        ),
        "in_baskets": await count(
            select(func.count(Drop.id)).where(Drop.claimed_at.is_(None), Drop.expires_at > now)
        ),
        "expired": await count(
            select(func.count(Drop.id)).where(Drop.claimed_at.is_(None), Drop.expires_at <= now)
        ),
        "active_prizes": await count(select(func.count(Prize.id)).where(Prize.is_active.is_(True))),
    }


# ---------------------------------------------------------------- призы
@router.get("/prizes")
async def list_prizes(
    _: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    prizes = (
        await session.execute(select(Prize).order_by(Prize.sort_order, Prize.id))
    ).scalars().all()
    total_weight = sum(p.weight for p in prizes if p.is_active and p.weight > 0) or 1
    items = []
    for p in prizes:
        data = p.to_dict(admin=True)
        data["chance"] = round(p.weight * 100 / total_weight, 2) if p.is_active else 0.0
        items.append(data)
    return {"items": items}


@router.post("/prizes", status_code=201)
async def create_prize(
    payload: PrizeIn,
    _: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    prize = Prize(**payload.model_dump())
    session.add(prize)
    await session.commit()
    await session.refresh(prize)
    return prize.to_dict(admin=True)


@router.put("/prizes/{prize_id}")
async def update_prize(
    prize_id: int,
    payload: PrizeIn,
    _: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    prize = await session.get(Prize, prize_id)
    if prize is None:
        raise HTTPException(status_code=404, detail="Приз не найден")
    for key, value in payload.model_dump().items():
        setattr(prize, key, value)
    await session.commit()
    await session.refresh(prize)
    return prize.to_dict(admin=True)


@router.delete("/prizes/{prize_id}")
async def delete_prize(
    prize_id: int,
    _: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    prize = await session.get(Prize, prize_id)
    if prize is None:
        raise HTTPException(status_code=404, detail="Приз не найден")
    await session.delete(prize)
    await session.commit()
    return {"ok": True}


@router.post("/upload")
async def upload_image(
    file: UploadFile = File(...),
    _: str = Depends(require_admin),
) -> dict:
    name = (file.filename or "image").lower()
    ext = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    if ext not in ALLOWED_IMAGE_EXT:
        raise HTTPException(status_code=400, detail="Только PNG, JPG, WEBP или GIF")

    content = await file.read()
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Файл больше 5 МБ")

    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^a-z0-9._-]", "", name.rsplit(".", 1)[0])[:40] or "image"
    filename = f"{safe}-{secrets.token_hex(6)}{ext}"
    (config.UPLOAD_DIR / filename).write_bytes(content)
    return {"url": f"/static/uploads/{filename}"}


# ---------------------------------------------------------------- заявки
@router.get("/drops")
async def list_drops(
    status: str = Query(default="claimed", pattern="^(claimed|fulfilled|pending|expired|all)$"),
    limit: int = Query(default=100, ge=1, le=500),
    _: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    now = utcnow()
    stmt = select(Drop, User).join(User, User.id == Drop.user_id)
    if status == "claimed":
        stmt = stmt.where(Drop.claimed_at.isnot(None), Drop.fulfilled_at.is_(None))
    elif status == "fulfilled":
        stmt = stmt.where(Drop.fulfilled_at.isnot(None))
    elif status == "pending":
        stmt = stmt.where(Drop.claimed_at.is_(None), Drop.expires_at > now)
    elif status == "expired":
        stmt = stmt.where(Drop.claimed_at.is_(None), Drop.expires_at <= now)
    stmt = stmt.order_by(Drop.created_at.desc()).limit(limit)

    items = []
    for drop, user in (await session.execute(stmt)).all():
        data = drop.to_dict(now)
        data.update({
            "user_id": user.id,
            "user_name": user.display_name,
            "username": user.username,
            "admin_note": drop.admin_note,
            "claimed_at": drop.claimed_at.isoformat() if drop.claimed_at else None,
        })
        items.append(data)
    return {"items": items}


@router.post("/drops/{drop_id}/fulfill")
async def fulfill_drop(
    drop_id: int,
    payload: NoteIn,
    _: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    drop = await session.get(Drop, drop_id)
    if drop is None:
        raise HTTPException(status_code=404, detail="Заявка не найдена")
    drop.fulfilled_at = utcnow()
    drop.admin_note = payload.note[:500]
    await session.commit()
    await bot_module.notify_user(
        drop.user_id,
        f"🎉 Приз <b>{drop.prize_title}</b> выдан."
        + (f"\n{payload.note}" if payload.note else ""),
    )
    return {"ok": True}


# ---------------------------------------------------------------- настройки
@router.get("/settings")
async def get_settings_route(
    _: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    rows = (await session.execute(select(Setting))).scalars().all()
    values = {row.key: row.value for row in rows}
    return {
        "spin_cooldown_hours": int(values.get("spin_cooldown_hours", 24)),
        "claim_window_hours": int(values.get("claim_window_hours", 24)),
        "app_title": values.get("app_title", "CYBER X GIFT"),
        "spin_enabled": values.get("spin_enabled", "1") == "1",
    }


@router.put("/settings")
async def update_settings(
    payload: SettingsIn,
    _: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    new_values = {
        "spin_cooldown_hours": str(payload.spin_cooldown_hours),
        "claim_window_hours": str(payload.claim_window_hours),
        "app_title": payload.app_title,
        "spin_enabled": "1" if payload.spin_enabled else "0",
    }
    for key, value in new_values.items():
        row = await session.get(Setting, key)
        if row is None:
            session.add(Setting(key=key, value=value))
        else:
            row.value = value
    await session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- пользователи
@router.get("/users")
async def list_users(
    q: str = Query(default="", max_length=64),
    limit: int = Query(default=100, ge=1, le=500),
    _: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    stmt = select(User).order_by(User.created_at.desc()).limit(limit)
    if q:
        like = f"%{q.lstrip('@').lower()}%"
        stmt = stmt.where(func.lower(User.username).like(like))
    users = (await session.execute(stmt)).scalars().all()
    return {
        "items": [
            {
                "id": u.id,
                "name": u.display_name,
                "spins_total": u.spins_total,
                "is_banned": u.is_banned,
                "last_spin_at": u.last_spin_at.isoformat() if u.last_spin_at else None,
            }
            for u in users
        ]
    }


@router.post("/users/{user_id}/reset-cooldown")
async def reset_cooldown(
    user_id: int,
    _: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    user.last_spin_at = None
    await session.commit()
    await bot_module.notify_user(user_id, "🔓 Кейс снова доступен — можно крутить.")
    return {"ok": True}


@router.post("/users/{user_id}/toggle-ban")
async def toggle_ban(
    user_id: int,
    _: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    user.is_banned = not user.is_banned
    await session.commit()
    return {"ok": True, "is_banned": user.is_banned}
