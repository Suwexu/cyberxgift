"""API мини-приложения. Авторизация — по подписанной Telegram initData."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from . import bot as bot_module
from . import config, logic
from .db import Drop, Prize, Setting, User, get_session, utcnow
from .security import AuthError, parse_init_data

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["app"])


class ClaimRequest(BaseModel):
    drop_id: int


async def get_settings(session: AsyncSession) -> dict:
    rows = (await session.execute(select(Setting))).scalars().all()
    return {row.key: row.value for row in rows}


def _int_setting(settings: dict, key: str, default: int) -> int:
    try:
        return int(settings.get(key, default))
    except (TypeError, ValueError):
        return default


async def current_user(
    x_init_data: Optional[str] = Header(default=None, alias="X-Init-Data"),
    session: AsyncSession = Depends(get_session),
) -> User:
    """Проверяет initData и возвращает пользователя, создавая его при первом входе."""
    try:
        data = parse_init_data(x_init_data or "", config.BOT_TOKEN, config.INITDATA_MAX_AGE)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    tg = data["user"]
    user = await session.get(User, int(tg["id"]))
    if user is None:
        user = User(id=int(tg["id"]))
        session.add(user)
    user.username = tg.get("username")
    user.first_name = tg.get("first_name")
    user.last_name = tg.get("last_name")
    user.photo_url = tg.get("photo_url")
    await session.commit()

    if user.is_banned:
        raise HTTPException(status_code=403, detail="Доступ закрыт")
    return user


async def _inventory(session: AsyncSession, user_id: int) -> list[dict]:
    now = utcnow()
    rows = (
        await session.execute(
            select(Drop)
            .where(Drop.user_id == user_id, Drop.claimed_at.is_(None), Drop.expires_at > now)
            .order_by(Drop.created_at.desc())
        )
    ).scalars().all()
    return [drop.to_dict(now) for drop in rows]


async def _active_prizes(session: AsyncSession) -> list[Prize]:
    return list(
        (
            await session.execute(
                select(Prize).where(Prize.is_active.is_(True)).order_by(Prize.sort_order, Prize.id)
            )
        ).scalars().all()
    )


@router.get("/health")
async def health() -> dict:
    return {"ok": True}


@router.post("/state")
async def state(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    settings = await get_settings(session)
    cooldown = _int_setting(settings, "spin_cooldown_hours", config.DEFAULT_SPIN_COOLDOWN_HOURS)
    prizes = await _active_prizes(session)
    return {
        "user": {
            "id": user.id,
            "name": user.display_name,
            "photo_url": user.photo_url,
            "spins_total": user.spins_total,
            "is_admin": user.id in config.ADMIN_IDS,
        },
        "app_title": settings.get("app_title", "CYBER X GIFT"),
        "spin_enabled": settings.get("spin_enabled", "1") == "1",
        "cooldown_hours": cooldown,
        "claim_window_hours": _int_setting(
            settings, "claim_window_hours", config.DEFAULT_CLAIM_WINDOW_HOURS
        ),
        "seconds_left": logic.seconds_until_next_spin(user.last_spin_at, cooldown),
        "inventory": await _inventory(session, user.id),
        "prizes": logic.drop_chances(prizes),
        "colors": logic.RARITY_COLORS,
    }


@router.post("/spin")
async def spin(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    settings = await get_settings(session)
    if settings.get("spin_enabled", "1") != "1":
        raise HTTPException(status_code=423, detail="Кейсы временно закрыты")

    cooldown = _int_setting(settings, "spin_cooldown_hours", config.DEFAULT_SPIN_COOLDOWN_HOURS)
    claim_window = _int_setting(settings, "claim_window_hours", config.DEFAULT_CLAIM_WINDOW_HOURS)

    # перечитываем пользователя с блокировкой строки, чтобы два запроса подряд
    # не смогли открутить два кейса одновременно
    fresh = (
        await session.execute(select(User).where(User.id == user.id).with_for_update())
    ).scalar_one()

    left = logic.seconds_until_next_spin(fresh.last_spin_at, cooldown)
    if left > 0:
        await session.rollback()
        raise HTTPException(
            status_code=429,
            detail=f"Следующий кейс через {logic.format_duration(left)}",
        )

    prizes = await _active_prizes(session)
    winner = logic.pick_prize(prizes)
    if winner is None:
        await session.rollback()
        raise HTTPException(status_code=503, detail="Призы закончились, загляни позже")

    now = utcnow()
    drop = Drop(
        user_id=fresh.id,
        prize_id=winner.id,
        prize_title=winner.title,
        prize_image_url=winner.image_url,
        prize_rarity=winner.rarity,
        created_at=now,
        expires_at=now + timedelta(hours=claim_window),
    )
    session.add(drop)

    if winner.stock is not None:
        await session.execute(
            update(Prize).where(Prize.id == winner.id).values(stock=Prize.stock - 1)
        )

    fresh.last_spin_at = now
    fresh.spins_total += 1
    await session.commit()
    await session.refresh(drop)

    return {
        "reel": logic.build_reel(prizes, winner),
        "winning_index": logic.WINNING_INDEX,
        "drop": drop.to_dict(now),
        "seconds_left": cooldown * 3600,
        "inventory": await _inventory(session, fresh.id),
    }


@router.post("/claim")
async def claim(
    payload: ClaimRequest,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    now = utcnow()
    drop = (
        await session.execute(
            select(Drop).where(Drop.id == payload.drop_id, Drop.user_id == user.id).with_for_update()
        )
    ).scalar_one_or_none()

    if drop is None:
        raise HTTPException(status_code=404, detail="Приз не найден")
    if drop.claimed_at:
        raise HTTPException(status_code=409, detail="Этот приз уже забран")
    if drop.status(now) == "expired":
        raise HTTPException(status_code=410, detail="Время вышло, приз сгорел")

    drop.claimed_at = now
    await session.commit()

    await bot_module.notify_admins(
        "🎁 <b>Забрали приз</b>\n"
        f"Игрок: {user.display_name} (<code>{user.id}</code>)\n"
        f"Приз: {drop.prize_title}\n"
        f"Заявка #{drop.id}"
    )
    await bot_module.notify_user(
        user.id,
        f"✅ Ты забрал приз: <b>{drop.prize_title}</b>\n"
        "Мы свяжемся с тобой для выдачи. Следующий кейс — через 24 часа.",
    )

    return {"ok": True, "inventory": await _inventory(session, user.id)}
