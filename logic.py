"""Игровая логика без зависимостей от БД и фреймворка — легко тестируется."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from typing import Optional, Sequence

# Сколько карточек прокручивается в ленте и на какой позиции стоит выигрыш
REEL_LENGTH = 60
WINNING_INDEX = 52

RARITY_COLORS = {
    "common": "#7d92b5",
    "uncommon": "#3aa3ff",
    "rare": "#7b5cff",
    "mythical": "#d34bff",
    "legendary": "#ff4d6d",
    "covert": "#ffb020",
}


def seconds_until_next_spin(
    last_spin_at: Optional[datetime],
    cooldown_hours: int,
    now: Optional[datetime] = None,
) -> int:
    """Сколько секунд осталось до следующей прокрутки. 0 — можно крутить."""
    if last_spin_at is None:
        return 0
    now = now or datetime.now(timezone.utc)
    if last_spin_at.tzinfo is None:
        last_spin_at = last_spin_at.replace(tzinfo=timezone.utc)
    ready_at = last_spin_at + timedelta(hours=cooldown_hours)
    return max(0, int((ready_at - now).total_seconds() + 0.999))


def pick_prize(prizes: Sequence, rng: Optional[random.Random] = None):
    """Взвешенный выбор приза. prizes — объекты с полями weight и stock."""
    rng = rng or random
    pool = [p for p in prizes if getattr(p, "weight", 0) > 0 and (p.stock is None or p.stock > 0)]
    if not pool:
        return None
    total = sum(p.weight for p in pool)
    point = rng.uniform(0, total)
    upto = 0.0
    for prize in pool:
        upto += prize.weight
        if point <= upto:
            return prize
    return pool[-1]


def build_reel(prizes: Sequence, winner, rng: Optional[random.Random] = None) -> list[dict]:
    """Лента карточек для анимации. На WINNING_INDEX стоит реальный выигрыш."""
    rng = rng or random
    visible = [p for p in prizes if getattr(p, "is_active", True)] or [winner]
    reel = []
    for i in range(REEL_LENGTH):
        prize = winner if i == WINNING_INDEX else rng.choice(visible)
        reel.append({
            "title": prize.title,
            "image_url": prize.image_url,
            "rarity": prize.rarity,
        })
    return reel


def drop_chances(prizes: Sequence) -> list[dict]:
    """Шансы выпадения в процентах — показываем игроку честные вероятности."""
    pool = [p for p in prizes if getattr(p, "weight", 0) > 0 and getattr(p, "is_active", True)]
    total = sum(p.weight for p in pool) or 1
    return [
        {
            "id": p.id,
            "title": p.title,
            "image_url": p.image_url,
            "rarity": p.rarity,
            "description": p.description,
            "chance": round(p.weight * 100 / total, 2),
        }
        for p in pool
    ]


def format_duration(seconds: int) -> str:
    """4210 -> '1 ч 10 мин'."""
    seconds = max(0, int(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours} ч {minutes} мин"
    if minutes:
        return f"{minutes} мин {secs} с"
    return f"{secs} с"
