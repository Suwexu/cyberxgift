# CYBER X GIFT — бот + Mini App с кейсами

Один сервис на Railway: телеграм-бот, мини-приложение с рулеткой в стиле кейсов CS,
корзина с призами, которые сгорают через 24 часа, и админ-панель.

## Что умеет

- Рулетка с лентой карточек и маркером, честные шансы считаются от весов призов.
- Прокрутка раз в 24 часа (интервал меняется в админке), защита от двойной прокрутки на уровне БД.
- Приз падает в корзину и живёт там 24 часа: игрок либо забирает его (карточка исчезает,
  админу приходит уведомление), либо приз сгорает по таймеру.
- Админ-панель: призы (название, картинка, редкость, вес, остаток, вкл/выкл), заявки на выдачу,
  игроки (сброс кулдауна, блокировка), настройки, загрузка картинок.
- Авторизация игрока — по подписи Telegram `initData`, подделать чужой ID нельзя.

## Структура

```
app/config.py      переменные окружения
app/db.py          модели: users, prizes, drops, settings
app/security.py    проверка initData и токены админки
app/logic.py       кулдаун, веса, лента рулетки
app/bot.py         aiogram: /start, уведомления
app/api.py         API мини-приложения: /state, /spin, /claim
app/admin_api.py   API админки
app/main.py        FastAPI: вебхук, статика, страницы
static/            index.html + app.js (игра), admin.html + admin.js (админка)
tests/test_core.py тесты логики без БД: python -m tests.test_core
```

---

# Деплой на Railway — по шагам

## Шаг 1. Бот в BotFather

1. Открой [@BotFather](https://t.me/BotFather) → `/newbot` → скопируй **токен**.
2. Узнай свой Telegram ID: напиши боту [@userinfobot](https://t.me/userinfobot) или запусти
   своего бота и отправь `/id`.

Кнопку мини-приложения настроим в шаге 6, когда домен уже будет работать.

## Шаг 2. Код в GitHub

```bash
cd cyberxgift
git init
git add .
git commit -m "CYBER X GIFT"
git branch -M main
git remote add origin https://github.com/ТВОЙ_ЛОГИН/cyberxgift.git
git push -u origin main
```

## Шаг 3. Проект в Railway

1. [railway.app](https://railway.app) → **New Project** → **Deploy from GitHub repo** → выбери репозиторий.
2. В том же проекте: **+ New** → **Database** → **Add PostgreSQL**.
3. Первый билд упадёт или запустится без бота — это нормально, переменных ещё нет.

Railway сам определит Python по `requirements.txt` и возьмёт команду запуска из `Procfile`.

## Шаг 4. Переменные окружения

Открой сервис с приложением → вкладка **Variables** → **Raw Editor** и вставь:

```
BOT_TOKEN=токен_из_BotFather
WEBAPP_URL=https://cyberxgift.ru
WEBHOOK_SECRET=случайная_строка_32_символа
SECRET_KEY=другая_случайная_строка
ADMIN_IDS=твой_telegram_id
ADMIN_PASSWORD=пароль_для_входа_в_админку
USE_WEBHOOK=true
UPLOAD_DIR=/app/static/uploads
DATABASE_URL=${{Postgres.DATABASE_URL}}
```

Случайные строки удобно получить так: `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

`DATABASE_URL` пиши именно ссылкой `${{Postgres.DATABASE_URL}}` — Railway подставит адрес базы сам.
Переменную `PORT=8080` задай явно: Railway маршрутизирует домен на конкретный порт, и если приложение
слушает другой, healthcheck будет падать с `service unavailable`.

## Шаг 5. Домен cyberxgift.ru

1. Сервис → **Settings** → **Networking** → **Custom Domain** → введи `cyberxgift.ru`.
2. Railway покажет CNAME-цель вида `xxxx.up.railway.app`. Добавь запись у регистратора домена.
   - Для поддомена (`app.cyberxgift.ru`) — обычный `CNAME`.
   - Для корневого домена нужен `ALIAS`/`ANAME`/CNAME-flattening. У reg.ru и большинства
     российских регистраторов этого нет — самый простой путь: перевести домен на
     бесплатный Cloudflare и добавить там `CNAME @ → xxxx.up.railway.app` (proxy можно
     оставить включённым).
3. Дождись, пока в Railway домен станет зелёным и выпустится сертификат (обычно 1–15 минут).
4. Проверь: `https://cyberxgift.ru/healthz` должен вернуть `{"status":"ok"}`.

Telegram принимает только HTTPS — сертификат обязателен, самоподписанный не подойдёт.

## Шаг 6. Кнопка мини-приложения

В BotFather:

- `/setmenubutton` → выбери бота → введи `https://cyberxgift.ru` → название кнопки, например `Кейс`.
- Дополнительно `/newapp` → выбери бота → загрузи иконку и описание, URL тот же.

Вебхук ставить руками не нужно: приложение прописывает его само при старте
(адрес `WEBAPP_URL + /telegram/webhook`, защищён секретом `WEBHOOK_SECRET`).

## Шаг 7. Том для загруженных картинок

Файловая система Railway обнуляется при каждом деплое, поэтому под картинки нужен диск:

Сервис → **Settings** → **Volumes** → **Add Volume** → Mount path: `/app/static/uploads`.

Без тома загруженные через админку картинки пропадут после редеплоя. Альтернатива — не грузить
файлы, а вставлять в поле «Ссылка на картинку» внешние URL (например, из Telegraph или S3).

## Шаг 8. Проверка

1. Открой бота → `/start` → кнопка **Открыть кейс**.
2. Крути кейс, приз должен упасть в корзину с таймером.
3. Открой `https://cyberxgift.ru/admin`, войди по `ADMIN_PASSWORD` — или отправь боту `/admin`
   и открой ссылку прямо из Telegram (тогда пароль не спросят, вход по твоему ID из `ADMIN_IDS`).
4. Замени тестовые призы на свои.

---

## Локальный запуск

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # заполни BOT_TOKEN и остальное
export $(grep -v '^#' .env | xargs)
export USE_WEBHOOK=false      # локально бот работает через long polling
unset DATABASE_URL            # тогда возьмётся SQLite-файл cyberxgift.db
uvicorn app.main:app --reload --port 8000
```

Чтобы открыть мини-приложение локально, нужен HTTPS-туннель, например `ngrok http 8000`,
и `WEBAPP_URL=https://адрес-из-ngrok`.

Тесты логики (не требуют БД и сети):

```bash
python -m tests.test_core
```

## Как настраивать призы

- **Вес** — относительная частота. Веса 700 / 250 / 50 дают шансы 70% / 25% / 5%.
  Проценты пересчитываются сами и показываются игрокам во вкладке «Содержимое».
- **Остаток** — пусто значит бесконечно; число уменьшается при каждом выпадении, на нуле приз
  перестаёт выпадать.
- **Редкость** задаёт цвет карточки: common, uncommon, rare, mythical, legendary, covert.
- Выключенный приз не выпадает и не показывается в списке, но остаётся в истории.

## Частые проблемы

| Симптом | Причина и решение |
|---|---|
| `Healthcheck failed — service unavailable` | Приложение не слушает тот порт, куда стучится Railway. Задай переменную `PORT=8080` и убедись, что стартовая команда — `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}`. Смотри вкладку **Deploy Logs**, а не Build Logs: там видна настоящая ошибка старта. |
| В Deploy Logs `Error: Invalid value for '--port'` | Переменная `PORT` пустая. Добавь `PORT=8080` в Variables. |
| Cloudflare: `ERR_TOO_MANY_REDIRECTS` или 521 | В Cloudflare режим SSL/TLS должен быть **Full**, а не Flexible. |
| В приложении «Открой приложение через бота» | Страницу открыли в обычном браузере — `initData` нет. Открывай через кнопку бота. |
| «Сессия устарела» | Мини-приложение провисело открытым больше суток, просто перезапусти его. |
| Бот молчит | Проверь логи Railway: `Вебхук установлен: …`. Если нет — не задан `BOT_TOKEN` или `WEBAPP_URL`. |
| Ошибка `sslmode` при старте | Ты подставил внешний URL базы вручную; используй `${{Postgres.DATABASE_URL}}` — параметр вырезается автоматически. |
| Картинки пропали после деплоя | Не подключён том на `/app/static/uploads` (шаг 7). |
| В админку не пускает из браузера | Не задан `ADMIN_PASSWORD`, либо токен истёк — войди заново. |

## Что стоит добавить потом

- Рассылку по всем игрокам из админки (учитывай лимит Telegram ~30 сообщений в секунду).
- Реферальную систему: дополнительная прокрутка за приглашённого друга.
- Логирование выдач в Google Sheets или отдельную вкладку истории.
