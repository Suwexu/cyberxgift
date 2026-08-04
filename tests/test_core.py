"""Тесты логики, не требующие БД и сети.  Запуск: python -m tests.test_core"""
import hashlib
import hmac
import json
import os
import random
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import logic  # noqa: E402
from app.security import (  # noqa: E402
    AuthError,
    create_admin_token,
    extract_bearer,
    parse_init_data,
    verify_admin_token,
)

BOT_TOKEN = "123456:TEST-TOKEN-FOR-UNIT-TESTS"
passed = failed = 0


def check(name, condition):
    global passed, failed
    if condition:
        passed += 1
        print(f"  ok   {name}")
    else:
        failed += 1
        print(f"  FAIL {name}")


def make_init_data(user_id=777, auth_date=None, token=BOT_TOKEN):
    """Собирает валидную initData так же, как это делает Telegram."""
    fields = {
        "auth_date": str(auth_date or int(time.time())),
        "query_id": "AAF_test",
        "user": json.dumps({"id": user_id, "first_name": "Иван", "username": "ivan"},
                           separators=(",", ":"), ensure_ascii=False),
    }
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


@dataclass
class FakePrize:
    id: int
    title: str
    weight: int
    stock: object = None
    is_active: bool = True
    rarity: str = "common"
    image_url: str = "img.png"
    description: str = ""


print("\n[1] Проверка подписи Telegram initData")
data = parse_init_data(make_init_data(), BOT_TOKEN)
check("валидная подпись принимается", data["user"]["id"] == 777)

try:
    parse_init_data(make_init_data(token="999:WRONG"), BOT_TOKEN)
    check("чужая подпись отклоняется", False)
except AuthError:
    check("чужая подпись отклоняется", True)

tampered = make_init_data().replace("id%3A777", "id%3A778")
try:
    parse_init_data(tampered, BOT_TOKEN)
    check("подмена user_id отклоняется", tampered == make_init_data())
except AuthError:
    check("подмена user_id отклоняется", True)

try:
    parse_init_data(make_init_data(auth_date=int(time.time()) - 90000), BOT_TOKEN, max_age=86400)
    check("просроченная initData отклоняется", False)
except AuthError:
    check("просроченная initData отклоняется", True)

try:
    parse_init_data("", BOT_TOKEN)
    check("пустая initData отклоняется", False)
except AuthError:
    check("пустая initData отклоняется", True)


print("\n[2] Токен админ-панели")
token = create_admin_token("admin", "secret-key", ttl=60)
check("свой токен проходит проверку", verify_admin_token(token, "secret-key")["sub"] == "admin")

try:
    verify_admin_token(token, "another-key")
    check("токен с чужим ключом отклоняется", False)
except AuthError:
    check("токен с чужим ключом отклоняется", True)

try:
    verify_admin_token(create_admin_token("admin", "secret-key", ttl=-5), "secret-key")
    check("истёкший токен отклоняется", False)
except AuthError:
    check("истёкший токен отклоняется", True)

check("Bearer разбирается", extract_bearer("Bearer abc.def") == "abc.def")


print("\n[3] Кулдаун 24 часа")
now = datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc)
check("новичок крутит сразу", logic.seconds_until_next_spin(None, 24, now) == 0)
check("через 23 ч ещё рано",
      logic.seconds_until_next_spin(now - timedelta(hours=23), 24, now) == 3600)
check("ровно через 24 ч можно",
      logic.seconds_until_next_spin(now - timedelta(hours=24), 24, now) == 0)
check("через 30 ч можно",
      logic.seconds_until_next_spin(now - timedelta(hours=30), 24, now) == 0)
check("naive datetime из SQLite обрабатывается",
      logic.seconds_until_next_spin((now - timedelta(hours=23)).replace(tzinfo=None), 24, now) == 3600)
check("формат времени", logic.format_duration(3660) == "1 ч 1 мин")


print("\n[4] Выпадение призов по весам")
prizes = [
    FakePrize(1, "Обычный", 700),
    FakePrize(2, "Редкий", 250),
    FakePrize(3, "Легендарный", 50),
]
rng = random.Random(42)
counts = {p.id: 0 for p in prizes}
for _ in range(60000):
    counts[logic.pick_prize(prizes, rng).id] += 1
share = {k: v / 60000 for k, v in counts.items()}
check(f"обычный ~70% (получили {share[1]:.1%})", 0.68 < share[1] < 0.72)
check(f"редкий ~25% (получили {share[2]:.1%})", 0.23 < share[2] < 0.27)
check(f"легендарный ~5% (получили {share[3]:.1%})", 0.04 < share[3] < 0.06)

check("приз с нулевым остатком не выпадает",
      all(logic.pick_prize([FakePrize(9, "Пусто", 100, stock=0), FakePrize(1, "Есть", 10)], rng).id == 1
          for _ in range(200)))
check("нулевой вес не выпадает",
      all(logic.pick_prize([FakePrize(9, "Выкл", 0), FakePrize(1, "Есть", 10)], rng).id == 1
          for _ in range(200)))
check("пустой список не ломает", logic.pick_prize([]) is None)
check("остаток 1 ещё доступен", logic.pick_prize([FakePrize(5, "Последний", 10, stock=1)], rng).id == 5)


print("\n[5] Лента рулетки")
winner = prizes[2]
reel = logic.build_reel(prizes, winner, rng)
check("длина ленты", len(reel) == logic.REEL_LENGTH)
check("выигрыш стоит на нужной позиции",
      reel[logic.WINNING_INDEX]["title"] == winner.title)
check("индекс не выходит за границы", 0 <= logic.WINNING_INDEX < logic.REEL_LENGTH)

chances = logic.drop_chances(prizes)
check("сумма шансов = 100%", abs(sum(c["chance"] for c in chances) - 100) < 0.05)


print("\n[6] Разбор DATABASE_URL от Railway")
for raw, expected in [
    ("postgresql://u:p@host:5432/db", "postgresql+asyncpg://u:p@host:5432/db"),
    ("postgres://u:p@host:5432/db", "postgresql+asyncpg://u:p@host:5432/db"),
    ("postgresql://u:p@host/db?sslmode=require", "postgresql+asyncpg://u:p@host/db"),
]:
    os.environ["DATABASE_URL"] = raw
    import importlib
    from app import config as cfg
    importlib.reload(cfg)
    check(f"{raw[:38]}... -> asyncpg", cfg.database_url() == expected)

os.environ.pop("DATABASE_URL", None)


print(f"\nИтого: {passed} успешно, {failed} провалено")
sys.exit(1 if failed else 0)
