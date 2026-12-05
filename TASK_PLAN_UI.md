# TASK PLAN UI — перший локальний інтерфейс GT TIRES HUNTER V1

Дата: 2026-12-05
Статус: план; реалізація виконується за явним дозволом користувача (обсяг нижче). Бізнес-логіку F001–F011 не змінюємо.

Позначення: **ТЕХНІЧНИЙ ВИБІР** — рішення про реалізацію (не бізнес-правило). Бізнес-правила беруться з уже реалізованих модулів F001–F011 без змін.

## 1. Файли

Створити:
- `app/web.py` — HTTP-сервер на `http.server`, маршрути, HTML-рендеринг, розбір multipart, запуск.
- `app/static/app.css` — стилі: світла тема, білий і світло-сірий фон, темний текст, акцент GT жовтий, компактні таблиці, адаптивність від 320 px.
- `app/static/app.js` — мінімальний JS: перемикач мобільної навігації і підтвердження імпорту.
- `tests/test_web.py` — тести інтерфейсу.

Змінити:
- `app/locales/ru.json`, `app/locales/uk.json` — додати ключі інтерфейсу. Набори ключів мають лишатися однаковими (`tests/test_i18n.py`).
- `TASK_REPORT.md`, `ROADMAP.md` — статус UI.

Не змінювати: `app/db.py` (міграції 1–5), модулі F001–F011, існуючі тести.

## 2. Функції (`app/web.py`)

- `prepare_database(path) -> dict` — створює БД, якщо її немає; для наявної БД перевіряє `PRAGMA integrity_check`. Якщо є невиконані міграції, `init_db` сам створює резервну копію (`pre-migration`). Повертає `{"path", "integrity", "applied_migrations"}`. Якщо integrity не `ok`, піднімає `RuntimeError` і сервер не стартує.
- `make_server(db_path, *, host="127.0.0.1", port=8765, uploads_dir=None, backups_dir=None) -> HTTPServer`.
- `class Handler(BaseHTTPRequestHandler)` — `do_GET`, `do_POST`; маршрутизація через словник.
- `parse_multipart(body: bytes, content_type: str) -> dict[str, Part]`, де `Part = (filename, data)`. Ліміт тіла перевіряється до розбору.
- `check_host(host_header, port) -> bool` — дозволені `127.0.0.1:<port>` і `localhost:<port>`.
- `check_origin(headers, port) -> bool` — для POST `Origin` (або `Referer`) має збігатися з дозволеним початком `http://127.0.0.1:<port>` або `http://localhost:<port>`.
- `e(value) -> str` — `html.escape(str(value))`, `None` → порожній рядок.
- `money_text(minor) -> str` — сума в копійках → текст з двома знаками: `Decimal(minor) / 100`, квантування `0.01`, `ROUND_HALF_UP`. Приклад: `125050` → `1250.50`, `150000` → `1500.00`, `12.5` → `0.13`.
- `page(lang, title, body, active) -> str` — загальний каркас: шапка, навігація, підключення `/static/app.css` і `/static/app.js`.
- Обробники сторінок: `home`, `catalog`, `search`, `offer_new`, `import_form`, `import_preview`, `import_commit`, `market`, `settings`, `backup`.

Константи: `DEFAULT_PORT = 8765`, `MAX_FORM_BYTES = 64 * 1024`, `MAX_UPLOAD_BYTES = 5 * 1024 * 1024 + 64 * 1024` (файл ліміт 5 МБ перевіряє `app/imports.py`, плюс накладні витрати multipart), `CATALOG_PAGE_SIZE = 50`, `UPLOAD_TOKEN = r"[0-9a-f]{32}"`.

## 3. Маршрути

GET:
- `/` — головна;
- `/catalog?page=N` — каталог (усі пропозиції, сортування за `id DESC`);
- `/search?...` — пошук через `search_offers()`;
- `/offers/new` — форма ручного введення;
- `/import` — форма CSV;
- `/market?...` — ринкова аналітика;
- `/settings` — налаштування;
- `/static/app.css`, `/static/app.js` — лише з фіксованого білого списку.

POST:
- `/offers/new` — `add_manual_offer()`;
- `/import/preview` — multipart: `file`, `source_name`, `encoding` → `preview_csv_import()`;
- `/import/commit` — `token`, `checksum`, `source_name`, `encoding` → `commit_csv_import()`;
- `/settings` — `ui_language`, `default_currency` → `set_setting()`;
- `/backup` — `backup_db()`.

Невідомий шлях → 404. Невідомий метод для відомого шляху → 405. Неправильний Host або Origin → 403.

## 4. Безпека

- Сервер слухає лише `127.0.0.1`. Зовнішній і LAN-доступ не відкривається.
- Перевірка `Host` (захист від DNS rebinding) і `Origin`/`Referer` для POST (захист від CSRF з чужих сайтів).
- Усі динамічні значення екрануються через `e()`. Посилання на джерела виводяться лише для `http`/`https` (уже перевіряє `offer_validation`), з `rel="noopener noreferrer"`.
- Заголовки: `Content-Security-Policy: default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; frame-ancestors 'none'`; `X-Content-Type-Options: nosniff`; `Referrer-Policy: no-referrer`.
- Шлях до файлу з HTTP не приймається. Завантажений CSV зберігається як `data/uploads/<uuid4 hex>.csv`; токен у формі має відповідати `[0-9a-f]{32}`, інакше відмова.
- Статика — лише з білого списку. Жодних читань файлів за параметрами запиту.
- Ліміти тіла: форма 64 КБ, завантаження 5 МБ + накладні витрати.
- Без зовнішніх ресурсів, API-ключів, парсерів сайтів і запитів до OLX, Prom чи інших сайтів.
- Шлях до БД задається лише при запуску (`--db`), не через HTTP.
- `prepare_database()` перед стартом: існуюча БД перевіряється і копіюється, нова створюється в `data/`. Жодна БД не перезаписується.

## 5. Сторінки і поведінка

### 5.1 Головна
- Лічильники: усіх пропозицій; нових (`condition = 'new'`); вживаних (`used_inspected`, `used_uninspected`); можливих дублікатів (`duplicate_status = 'possible'`).
- Останні 10 пропозицій за `id DESC`.
- Стан БД: шлях, розмір, максимальна версія міграції, результат `integrity_check`.
- Джерела: «Ручне введення» — підключено; «Файл CSV» — підключено (файловий імпорт); «OLX», «Prom», «Інші сайти» — **не підключено**.

### 5.2 Каталог
- Таблиця: розмір (`size_key`), бренд, модель, стан, ціна (`money_text`), валюта, одиниця/комплект (`price_is_per`), кількість, постачальник, посилання, дата додавання (`created_at`).
- Пагінація: 50 рядків на сторінку, `page` від 1 до `MAX_PAGE`. Некоректний `page` → повідомлення про помилку, а не 500.

### 5.3 Пошук
- Поля: розмір, бренд, модель, стан (порожньо / `new` / `used` / точні значення), ціна від, ціна до, валюта, постачальник, «приховати можливі дублікати», сортування (`price_asc` / `price_desc`), сторінка.
- GET-форма, параметри в URL. Виклик `search_offers(conn, params)`. `SearchParamError` → список помилок `поле: повідомлення` над таблицею.
- Розмір нормалізується через `parse_tire_size_parts()` всередині `search_offers`.

### 5.4 Ручне введення
- Поля: `source_name`, `size`, `price`, `currency`, `quantity`, `condition`, `title`, `brand`, `model`, `listing_id`, `url`, `price_is_per`.
- Виклик `add_manual_offer(conn, data)`.
- `OfferValidationError` → форма повторно з помилками біля полів і збереженими введеними значеннями (екрановано).
- Успіх `imported` → `303` на `/catalog?msg=imported&id=N`.
- `duplicate` → `303` на `/catalog?msg=duplicate&id=N`; `possible_duplicate` → `/catalog?msg=possible&id=N`.
- Параметр `msg` має бути з білого списку; `id` — ціле число.

### 5.5 Імпорт CSV
1. Форма: файл `.csv`, `source_name` (обов'язкове), `encoding` (`utf-8-sig` / `cp1251`).
2. `POST /import/preview`: розбір multipart; тіло ≤ `MAX_UPLOAD_BYTES`; файл зберігається в `data/uploads/<token>.csv`; `preview_csv_import(conn, path, source_name, encoding=...)`. Показуються: підсумок (`summary`), відповідність колонок (`mapping`), ігноровані колонки, `checksum`, таблиця перших 200 рядків зі статусами і помилками.
3. `ImportRejected` → повідомлення; тимчасовий файл видаляється.
4. Підтвердження — окрема кнопка «Імпортувати» з `token`, `checksum`, `source_name`, `encoding`.
5. `POST /import/commit`: токен перевіряється регулярним виразом; файл має існувати; `commit_csv_import(conn, path, source_name, expected_checksum=checksum, encoding=...)`. Результат: імпортовано / дублікати / помилки. Після успішного commit файл видаляється.
6. Невідповідний `checksum` → `ImportRejected` з повідомленням «файл змінився після перегляду», нічого не записується.
7. Резервна копія `pre-import` створюється модулем імпорту автоматично.

### 5.6 Ринкова аналітика
- Форма: `size` (обов'язкове), `condition` (`new` / `used_inspected` / `used_uninspected`), `currency` (`UAH` / `USD` / `EUR`), `brand` і `model` (необов'язкові).
- Розмір → `parse_tire_size_parts()["canonical"]`; бренд → `normalize_brand()["brand_key"]`; модель → `normalize_model_key()`.
- Критерії: `{"size_key", "condition", "currency", "brand_key", "model_key"}` (порожні опційні → `None`).
- `rows = load_market_rows(conn, criteria)`; `stats = compute_market_stats(rows, criteria, as_of=now_utc)`.
- Відображення: статус (`normal` / `low_confidence` / `insufficient_data`), довіра, `sample_size`, `source_count`, `min`, `p25`, `median`, `p75`, `max` (через `money_text`; `None` → «—»).
- `insufficient_data` → банер «Недостатньо даних: медіана не розраховується»; медіану не показувати.
- Виключені пропозиції: зведення за причинами (`not_comparable`, `price_per_set`, `possible_duplicate`, `stale`, `invalid_created_at`) з переліком ID (до 100 рядків).

Приклад перевірки (значення в копійках, `n = 4`, `status = low_confidence`):
значення `[100000, 120000, 150000, 200000]`; `p25`: позиція `(4-1)·0.25 = 0.75` → `100000 + (120000-100000)·0.75 = 115000` → **1150.00 UAH**; `median`: позиція `1.5` → `120000 + 30000·0.5 = 135000` → **1350.00 UAH**; `p75`: позиція `2.25` → `150000 + 50000·0.25 = 162500` → **1625.00 UAH**.
Приклад `n = 5`: `[120000, 135000, 150000, 165000, 180000]` → `median` позиція 2 → **1500.00**, `p25` → **1350.00**, `p75` → **1650.00**.
Приклад `n = 2`: `[100000, 200000]` → `insufficient_data`, медіана не показується.

### 5.7 Налаштування
- `ui_language` (`ru` / `uk`) — зміна мови без втрати даних: змінюється лише рядок у `settings`.
- `default_currency` (`UAH` / `USD` / `EUR`).
- Некоректне значення → повідомлення; `set_setting()` його відхиляє.
- Кнопка «Створити резервну копію» → `POST /backup` → `backup_db(db_path, label="manual")`; показується ім'я файлу і час. Резервні копії лежать у `data/backups/` (ігнорується Git).

## 6. Тестування (`tests/test_web.py`)

Сервер запускається в потоці на `127.0.0.1` з портом `0` і тимчасовою БД. Клієнт — `http.client` (щоб не слідувати за редиректами автоматично і контролювати заголовки). Без сторонніх пакетів.

Базові:
1. `GET /` → 200, містить «GT TIRES HUNTER», лічильники `0`.
2. Заголовки CSP, `nosniff`, `no-referrer` присутні.
3. Невідомий шлях → 404; `/static/../../app/db.py` і `/static/%2e%2e/app.py` → 404.
4. `Host: evil.example` → 403; POST без `Origin` → 403; POST з чужим `Origin` → 403.
5. `make_server()` прив'язується до `127.0.0.1`.

Ручне введення:
6. Валідна пропозиція → 303 на `/catalog?msg=imported&id=…`; каталог показує ціну `1250.50` і постачальника.
7. Відсутня ціна → 200, помилка біля поля `price`, введені значення збережено.
8. Повторне додавання того самого → `msg=duplicate`.
9. Екранування: `title = "<script>alert(1)</script>"` → у HTML є `&lt;script&gt;`, сирого `<script>alert` немає.
10. Некоректний `msg` у URL → повідомлення не виводиться, без 500.

Пошук:
11. Фільтр за розміром і станом повертає тільки відповідні рядки.
12. `price_min=abc` → список помилок, без 500.
13. `sort=price_desc` → порядок спадний.
14. `page=0` або `page=abc` → помилка, без 500.

CSV:
15. Preview → 200, підсумок, токен; файл у `uploads/`.
16. Commit з правильним `checksum` → рядки записані; файл видалено.
17. Commit з неправильним `checksum` → «файл змінився», рядки не записано.
18. Commit з токеном `../x` або не-hex → відмова, без доступу до файлової системи.
19. Файл не `.csv` → помилка; файл більший за 5 МБ → 413 або повідомлення, файл не збережено.
20. Файл з порожніми рядками даних → «файл не містить рядків даних».

Аналітика:
21. 5 пропозицій однакового розміру/стану → `normal`, медіана `1500.00` (приклад `n = 5`).
22. 2 пропозиції → `insufficient_data`, медіани немає, є банер.
23. Пропозиція з `price_is_per = set` → у переліку виключених з причиною `price_per_set`.
24. Приклад `n = 4` → `p25 = 1150.00`, `median = 1350.00`, `p75 = 1625.00`.

Налаштування та резервні копії:
25. Зміна мови на `uk` → сторінка містить «Налаштування»; кількість пропозицій не змінилась.
26. Некоректна мова → помилка, значення не змінено.
27. `POST /backup` → файл з’явився в `backups/`.

Підготовка БД:
28. `prepare_database()` на новому шляху створює файл і застосовує 5 міграцій.
29. `prepare_database()` на існуючій БД не видаляє дані.

Модулі:
30. `parse_multipart` — звичайний випадок, відсутній `boundary` → помилка, перевищений ліміт → помилка.
31. `money_text(125050) == "1250.50"`, `money_text(0) == "0.00"`, `money_text(1) == "0.01"`.
32. `check_host` і `check_origin`: дозволені і заборонені варіанти.

Перевірка: `C:\Users\1\GT_TIRES_HUNTER\.venv\Scripts\python.exe -B -m unittest discover -s tests -t .` — усі тести (наявні 332 і нові).

## 7. Запуск

- Команда з кореня проєкту: `C:\Users\1\GT_TIRES_HUNTER\.venv\Scripts\python.exe -m app.web`.
- Параметри: `--port 8765` (за замовчуванням), `--db data\gt_tires_hunter.db` (за замовчуванням).
- Після старту в консолі: `GT TIRES HUNTER: http://127.0.0.1:8765/`. Зупинка — Ctrl+C.
- Сервер не запускається як служба і не відкривається назовні.

## 8. Git

- План — окремий коміт (`TASK_PLAN_UI.md`), push у `gt-tires-hunter`.
- Реалізація — окремий коміт, push у `gt-tires-hunter`. Без force, reset, stash.
- Перед кожним комітом — `git diff` і `git status`. Після push — `git ls-remote`.
- `main` і `backup-before-gt-tires-hunter` не змінюються.
- Файли БД, `data/`, `backups/`, `uploads/` не додаються в Git (вже в `.gitignore`).

## 9. Свідомо НЕ входить

- F012 (продавці), таблиця `sellers`, нові міграції, зміна міграцій 1–5.
- Зміни бізнес-логіки F001–F011 і рефакторинг модулів.
- Живі джерела: OLX, Prom, парсери, API-ключі, Playwright.
- Вебінтерфейс картки продавця (S12 відкрито).
- Deal Negotiator, Delivery Intelligence і будь-які автоматичні повідомлення продавцям.
- LLM, Docker, PostgreSQL, React, сторонні пакети.
- LAN, зовнішній доступ, HTTPS, облікові записи.
- Редагування і видалення пропозицій, експорт.
- Фонові задачі, таймери, автоматичне оновлення даних.

## 10. Ризики і технічні вибори

- **ТЕХНІЧНИЙ ВИБІР:** `HTTPServer` (однопотоковий) замість `ThreadingHTTPServer`: локальний інструмент для одного користувача; з'єднання з SQLite відкривається і закривається на кожний запит.
- **ТЕХНІЧНИЙ ВИБІР:** порт `8765`, БД `data/gt_tires_hunter.db`.
- **Ризик:** тимчасові файли попереднього перегляду накопичуються в `data/uploads/`, якщо імпорт не підтверджено. Очищення старих файлів у цій версії не реалізовано; файли ігноруються Git.
- **Ризик:** власний розбір multipart. Покривається тестами (пункти 15–19, 30).
- **Ризик:** повідомлення валідації з `app/` мають змішану мову (ru/uk). Показуємо як є; переклад — окрема задача.
- **Ризик:** `Origin` відсутній у деяких старих клієнтах. Для POST вимагаємо `Origin` або `Referer` — браузери надсилають один із них.
