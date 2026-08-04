"""Модели данных и подключение к БД (SQLAlchemy 2.0, async)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import AsyncIterator, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from . import config


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # telegram user id
    username: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    first_name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    last_name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    photo_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    spins_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_spin_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    drops: Mapped[list["Drop"]] = relationship(back_populates="user")

    @property
    def display_name(self) -> str:
        if self.username:
            return f"@{self.username}"
        return " ".join(x for x in (self.first_name, self.last_name) if x) or f"id{self.id}"


class Prize(Base):
    __tablename__ = "prizes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    image_url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rarity: Mapped[str] = mapped_column(String(32), default="common", nullable=False)
    weight: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    # None = бесконечно, иначе уменьшается при каждом выпадении
    stock: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    def to_dict(self, admin: bool = False) -> dict:
        data = {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "image_url": self.image_url,
            "rarity": self.rarity,
        }
        if admin:
            data.update({
                "weight": self.weight,
                "stock": self.stock,
                "is_active": self.is_active,
                "sort_order": self.sort_order,
            })
        return data


class Drop(Base):
    """Выпавший приз, лежащий в корзине пользователя."""

    __tablename__ = "drops"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    prize_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("prizes.id", ondelete="SET NULL"), nullable=True
    )
    # копии полей приза на момент выпадения — чтобы история не менялась при правках в админке
    prize_title: Mapped[str] = mapped_column(String(128), nullable=False)
    prize_image_url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    prize_rarity: Mapped[str] = mapped_column(String(32), default="common", nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claimed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    fulfilled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    admin_note: Mapped[str] = mapped_column(Text, default="", nullable=False)

    user: Mapped[User] = relationship(back_populates="drops")

    def status(self, now: Optional[datetime] = None) -> str:
        now = now or utcnow()
        if self.claimed_at:
            return "fulfilled" if self.fulfilled_at else "claimed"
        return "expired" if _aware(self.expires_at) <= now else "pending"

    def to_dict(self, now: Optional[datetime] = None) -> dict:
        now = now or utcnow()
        expires = _aware(self.expires_at)
        return {
            "id": self.id,
            "title": self.prize_title,
            "image_url": self.prize_image_url,
            "rarity": self.prize_rarity,
            "status": self.status(now),
            "created_at": _aware(self.created_at).isoformat(),
            "expires_at": expires.isoformat(),
            "seconds_left": max(0, int((expires - now).total_seconds())),
        }


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="", nullable=False)


def _aware(value: datetime) -> datetime:
    """SQLite возвращает naive datetime — приводим всё к UTC-aware."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


engine = create_async_engine(config.DATABASE_URL, pool_pre_ping=True, future=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


DEFAULT_SETTINGS = {
    "spin_cooldown_hours": str(config.DEFAULT_SPIN_COOLDOWN_HOURS),
    "claim_window_hours": str(config.DEFAULT_CLAIM_WINDOW_HOURS),
    "app_title": "CYBER X GIFT",
    "spin_enabled": "1",
}


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as session:
        existing = {row[0] for row in (await session.execute(select(Setting.key))).all()}
        for key, value in DEFAULT_SETTINGS.items():
            if key not in existing:
                session.add(Setting(key=key, value=value))

        count = len((await session.execute(select(Prize.id))).all())
        if count == 0:
            for prize in _seed_prizes():
                session.add(prize)
        await session.commit()


def _seed_prizes() -> list[Prize]:
    """Стартовый набор призов, чтобы приложение сразу работало."""
    return [
        Prize(title="Стикер CYBER X", description="Набор стикеров в подарок",
              rarity="common", weight=400, sort_order=1,
              image_url="/static/img/placeholder.svg"),
        Prize(title="Промокод 5%", description="Скидка на любой заказ",
              rarity="uncommon", weight=250, sort_order=2,
              image_url="/static/img/placeholder.svg"),
        Prize(title="Промокод 15%", description="Скидка на любой заказ",
              rarity="rare", weight=150, sort_order=3,
              image_url="/static/img/placeholder.svg"),
        Prize(title="Ключ Steam", description="Случайная игра из библиотеки",
              rarity="mythical", weight=80, sort_order=4,
              image_url="/static/img/placeholder.svg"),
        Prize(title="Скин ★ Нож", description="Ножевой скин на твой выбор",
              rarity="legendary", weight=15, sort_order=5,
              image_url="/static/img/placeholder.svg"),
        Prize(title="Gift 1000 ₽", description="Подарочная карта",
              rarity="covert", weight=5, sort_order=6,
              image_url="/static/img/placeholder.svg"),
    ]
