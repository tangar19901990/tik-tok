# FUNCTION REGISTER — GT TIRES HUNTER V1

Статусы: `planned` · `in_progress` · `implemented` (тесты пройдены) · `blocked`.

| ID | Функция | Модуль | Зависимости | Статус | Тесты |
|----|---------|--------|-------------|--------|-------|
| F001 | `init_db` + `schema_migrations` | `app/db.py` | стандартная библиотека `sqlite3` | implemented | `tests/test_db.py` — 10 тестов OK |
| F002 | `backup_db` | `app/db.py` | стандартная библиотека `sqlite3` (F001) | implemented | `tests/test_backup.py` — 6 тестов OK |
| F003 | `get_setting` / `set_setting` | `app/settings.py`, миграция 1 в `app/db.py` | `sqlite3` (F001) | implemented | `tests/test_settings.py` — 8 тестов OK |
| F004 | i18n RU/UA: `get_text`, `get_ui_text`, проверки ключей | `app/i18n.py`, `app/locales/{uk,ru}.json` | F003 (`get_setting`) | implemented | `tests/test_i18n.py` — 15 тестов OK |
| F005 | Импорт товаров: CSV, ручной ввод, парсер размера, валидатор, дубликаты, превью | `app/tire_size.py`, `app/offer_validation.py`, `app/offers.py`, `app/imports.py`, миграция 2 в `app/db.py` | `sqlite3` (F001), `csv` (стандартная библиотека), F002 (`backup_db`) | implemented | `tests/test_tire_size.py` — 6; `tests/test_offer_validation.py` — 16; `tests/test_offers.py` — 10; `tests/test_imports.py` — 23 (всего 55) |
| F006 | Нормалізація розміру, бренду і моделі: `size_key`, `brand_key`, `model_key`, міграція 3, бекфіл, ключі для можливих дублів | `app/tire_size.py`, `app/normalization.py`, `app/offer_keys.py`, `app/offer_validation.py`, `app/offers.py`, міграція 3 в `app/db.py` | F005, F002 (`backup_db`) | implemented | `tests/test_tire_size.py` — 11; `tests/test_normalization.py` — 10; `tests/test_offer_keys.py` — 7; `tests/test_offers.py` — 24 (нових 14); всього 130 тестів |
| F007 | Пошук і фільтрація пропозицій: розмір, стан, бренд, модель, ціна (від/до), постачальник, сортування, пагінація, `hide_possible` | `app/search.py`, міграція 4 в `app/db.py`, `source_key` у `app/offers.py` / `app/offer_validation.py` / `app/offer_keys.py` / `app/normalization.py` | F006, F003 (`get_setting`, `default_currency`) | implemented | `tests/test_search.py` — 44 нових; всього 174 тести |
| F008 | Ринкова статистика: медіана, P25, P75, мін/макс, розмір вибірки, правила довіри, застарілість, виключення з причинами | `app/market_stats.py` (без міграції) | F006, F007 (індекс `idx_offers_size_condition_price`), `datetime` (стандартна бібліотека) | implemented | `tests/test_market_stats.py` — 23 нових; всього 197 тестів |
| F009 | Собівартість (`landed_cost`) і економія відносно медіани F008: режим без ПДВ, невідомі витрати без підстановки нуля, валідація валют і статусів ринку | `app/landed_cost.py` (без міграції) | F008 (статус і медіана ринку як вхід), без БД | implemented | `tests/test_landed_cost.py` — 38 нових; всього 235 тестів |
| F010 | Прибуток, ROI, маржа і ціна беззбитковості: `calculate_profit`; ціна за замовчуванням — медіана F008, ручна ціна без ринкових даних; фіксована комісія за одиницю; лише повна партія | `app/profit.py` (без міграції) | F009 (`total_landed_minor`), F008 (медіана як ціна за замовчуванням), без БД | implemented | `tests/test_profit.py` — 47 нових; всього 282 тести |
| F011 | Оцінка угоди `deal_score`: вигода 45, стан 25, сумісність 15, ринкові дані 15; покриття, обмеження, hard-stop; окрема функція збереження історії | `app/deal_score.py`, міграція 5 (`deal_analyses`) в `app/db.py` | F009 (`saving_percent`), F008 (статус і `sample_size`), `app/offers.py` (тести); без читання `sellers` | implemented | `tests/test_deal_score.py` — 50 нових; всього 332 тести |
| F012 | База продавців: картка продавця, зв'язок із пропозиціями, історія цін, нормалізований телефон, статус перевірки, пошук і дублікати | `app/sellers.py` (планується, не створено) | F005–F006 (`offers`), F008 не потрібна | planned | `tests/test_sellers.py` (планується) |

## F001 — `init_db` + `schema_migrations`

- `connect(path)` — соединение с `isolation_level=None` и `PRAGMA foreign_keys = ON`.
- `init_db(path, migrations=MIGRATIONS)` — возвращает список версий, применённых при этом вызове.
  - Если есть ожидающие миграции или таблица `schema_migrations` отсутствует у непустой БД, перед изменениями схемы создаётся резервная копия через `backup_db(label="pre-migration")`.
  - Таблица `schema_migrations(version, name, applied_at)` создаётся при первом запуске.
  - Каждая миграция выполняется в собственной транзакции `BEGIN IMMEDIATE`: проверка версии, SQL-операторы и запись версии — в одной транзакции; при ошибке — `ROLLBACK`.
  - `executescript` не используется.
- `MIGRATIONS` — содержит миграцию 1 `create_settings` (таблица `settings`, нужна F003). Фиктивных миграций нет.

## F002 — `backup_db`

- `backup_db(path, backup_dir=None, label="manual")` — копия через SQLite Backup API в `backups/<имя>.<label>-<UTC>.db` рядом с БД (или в `backup_dir`).
  - Бросает `FileNotFoundError`, если БД не существует, и ничего не создаёт.
  - После копирования выполняет `PRAGMA integrity_check` над копией; при ошибке копия удаляется и бросается `sqlite3.DatabaseError`.
  - Возвращает `Path` созданной копии.
- `init_db` использует эту функцию для резервирования перед миграциями.
- Экспорт и восстановление из копии не входят в F002.

## F003 — `get_setting` / `set_setting`

- Таблица `settings(key, value, updated_at)` создаётся миграцией 1 `create_settings` в `app/db.py`.
- `get_setting(conn, key)` — возвращает сохранённое значение или значение по умолчанию.
- `set_setting(conn, key, value)` — создаёт или обновляет запись (`INSERT ... ON CONFLICT DO UPDATE`), возвращает значение.
- Ключи и значения (`app/settings.py`):
  - `ui_language`: по умолчанию `ru`; допустимо `ru`, `uk`.
  - `default_currency`: по умолчанию `UAH`; допустимо `UAH`, `USD`, `EUR`.
- Неизвестный ключ и недопустимое или нестроковое значение дают `ValueError`; запись при этом не происходит.
- Соединение передаётся вызывающим кодом; функции не открывают его сами.

## F004 — i18n RU/UA

- Переводы: `app/locales/uk.json` и `app/locales/ru.json` (плоские словари ключ → строка, UTF-8).
- `load_catalog(lang)` — читает и проверяет каталог: объект, все ключи и значения строки, значения не пустые и не из одних пробелов. Языки: `ru`, `uk`; иначе `ValueError`.
- `get_text(lang, key)` — текст по ключу; неизвестный ключ даёт `KeyError` (без тихого фолбэка на другой язык).
- `get_ui_text(conn, key)` — текст на языке `ui_language` из F003 (по умолчанию `ru`).
- `find_missing_keys(catalogs)` — для каждого языка возвращает отсортированный список ключей, которых в нём нет.
- `check_locales()` — проверяет реальные каталоги; пустой результат означает одинаковый набор ключей.

## F005 — импорт товаров

- Миграция 2 `create_imports_and_offers` (`app/db.py`): таблицы `imports` и `offers` с CHECK-ограничениями и индексами. Применяется через `init_db`; перед ней существующая непустая БД копируется в `backups/…pre-migration…`. Повторный `init_db` схему не меняет.
- `parse_tire_size(raw)` (`app/tire_size.py`) — канонический вид `385/65 R22.5`; принимаются `385 65 22.5`, `385/65R22.5`, префикс `VF` (`VF 620/70 R26`). Диапазоны: профиль 20–100, посадка 10–30.
- `validate_offer(data)` (`app/offer_validation.py`) — единый валидатор для CSV и ручного ввода. Возвращает `(clean, warnings)` или `OfferValidationError` со списком `{field, message}` (все ошибки сразу).
  - `parse_price` — целые минорные единицы (`price_minor`), без float; допускаются пробелы и `,`/`.` с 1–2 знаками.
  - `parse_quantity` — целое от 1; `parse_currency` — UAH/USD/EUR (`грн` → UAH).
  - `parse_condition` — классы `new`, `used_inspected`, `used_uninspected`, `retreaded`, `carcass_only`, `unknown`; нераспознанное значение → `unknown` с предупреждением.
  - `parse_url` — только `http`/`https`; ссылка не открывается.
  - Название или пара бренд+модель обязательны; `source_name` обязателен.
- `add_manual_offer(conn, data)` и `find_offers(conn, size=, condition=)` (`app/offers.py`). Ручной ввод создаёт запись `imports` с `kind='manual'`, поэтому у каждой пропозиции есть `import_id`. Фильтр `condition='new'` и `'used'` (`used_inspected` + `used_uninspected`) возвращает группы отдельно.
- `preview_csv_import` и `commit_csv_import(…, expected_checksum=…)` (`app/imports.py`).
  - Превью выполняется в транзакции и откатывается, поэтому результат совпадает с фиксацией.
  - Фиксация проверяет SHA-256 файла; перед записью делается `backups/…pre-import…` (если БД непуста).
  - Частичный импорт: валидные строки записываются, невалидные пропускаются с деталями; отчёт сохраняется в `imports.report_json`.
  - Ограничения: файл `.csv` до 5 МБ, до 5000 строк; кодировка явно `utf-8-sig` или `cp1251`; разделитель `,` или `;` определяется автоматически; заголовки на русском, украинском и английском (`размер`, `size`, `Размер`).
- Дубликаты:
  - Точный (то же `source_name` и `listing_id`, либо `source_url`): не вставляется, статус `duplicate`, флаг `price_changed`.
  - Возможный (другое `source_name`, тот же размер, стан, цена, валюта, количество и бренд+модель): вставляется, `duplicate_status='possible'`, ссылка `duplicate_of_id`.
- Не входит в F005: XLSX/JSON/XML, таблица `sources`, полная нормализация брендов и вариантов (это F006), экспорт CSV.

## F006 — нормализация розмірів, брендів і моделей

- Миграция 3 `add_offer_keys` (`app/db.py`): колонки `width_mm`, `aspect`, `rim`, `size_suffix`, `size_key`, `load_index`, `speed_index`, `brand_raw`, `brand_key`, `model_raw`, `model_key`; индексы `(size_key, brand_key, model_key)` и `(width_mm, aspect, rim)`. Существующая БД получает резервную копию `pre-migration` до изменений.
- Бекфіл (`app/offer_keys.py`, `backfill_offer_keys`): после `init_db` заполняет ключи для строк с `size_key IS NULL`, разбирая `size_raw`. Оригиналы (`brand`, `model`, `size_raw`, `size_normalized`, `raw_json`) не меняются. Нераспознанные строки остаются с `NULL` и не вызывают ошибок. Повторный `init_db` не меняет данные.
- `parse_tire_size_parts(raw)` (`app/tire_size.py`): канонический вид `385/65 R22.5`; принимаются запятая в посадке (`R22,5`), дефисы (`385-65-R22.5`), `R22.50`, префикс `VF`. Суффиксы `LT`/`TL` входят в ключ (`385/65 R22.5 LT` — отдельный товар). Индексы нагрузки и скорости (`158L`) разбираются, но не входят в ключ. Неизвестный суффикс и дробная посадка, кроме `.5`, отклоняются.
- `normalize_brand(raw)` и `normalize_model_key(raw)` (`app/normalization.py`): ключ = casefold с удалением пробелов, дефисов, подчёркиваний и точек. `+` и цифры сохраняются. Синонимы бренда — Python-словарь (`Bridgestone Corp` → `bridgestone`, `Мішлен` → `michelin`). Неизвестный бренд не заменяется. Таблицы брендов нет.
- `validate_offer` возвращает `size_key`, `brand`/`brand_raw`/`brand_key`, `model`/`model_raw`/`model_key`, размерные поля. Интерфейс не изменился, CSV и ручной ввод используют один валидатор.
- Можливі дублікати (`app/offers.py`): сравнение по `size_key`, `brand_key`, `model_key`, `condition`, цене, валюте, количеству, разным `source_name`. Если нет `brand_key` или `model_key`, проверка не выполняется (это строже, чем в F005, где достаточно было одного поля). Точные дубликаты не менялись.
- `find_offers(…, width=, aspect=, rim=)` и `size=` по `size_key`. Фильтр `size` не сливает разные суффиксы.
- Не входит в F006: полный словарь брендов, нечёткое сопоставление, таблица брендов, XLSX.

## F008 — ринкова статистика

- `compute_market_stats(rows, criteria, *, as_of, stale_days=30, exclude_possible_duplicates=True)` (`app/market_stats.py`): чиста функція без запису в БД. Повертає `status`, `confidence`, `sample_size`, `source_count`, `min`, `p25`, `median`, `p75`, `max`, `excluded` з причинами, `comparability`, `formula_version` (`market_stats-v1`).
- Критерії порівнянності обов'язкові: `size_key`, `condition`, `currency`. Необов'язкові: `brand_key`, `model_key`. Нові й б/в ніколи не змішуються, бо `condition` порівнюється точно.
- Квартилі: лінійна інтерполяція (`percentile`). Значення в мінорних одиницях, округлені до 2 знаків.
- Розмір вибірки: менше 3 → `insufficient_data`, діапазон не повертається; 3–4 → `low_confidence`; 5 і більше → `normal`.
- Застарілість: пропозиція старша за 30 днів від `as_of` за `created_at` виключається з причиною `stale`. Межа 30 днів включно.
- Інші причини виключення: `price_per_set`, `possible_duplicate` (за замовчуванням), `not_comparable`, `invalid_created_at`.
- `load_market_rows(conn, criteria)`: лише читання; використовує індекс `idx_offers_size_condition_price`.
- Не входить у F008: landed cost, економія, ROI, deal score, `last_seen_at` (міграція 5 не створювалась), UI.
- Тести: `tests/test_market_stats.py` — 23 нових; повний набір 197 OK.

## F010 — прибуток, ROI, маржа, ціна беззбитковості

- `calculate_profit(*, total_landed_minor, quantity, landed_currency, sale_currency, sale_price_per_unit_minor=None, market_median_minor=None, market_status=None, market_currency=None, sale_fee_per_unit_minor, fixed_sale_costs_minor)` (`app/profit.py`): чиста функція, без БД.
  - Ціна: ручна (`sale_price_per_unit_minor`) або медіана F008, якщо ціну не задано. Ручна ціна не потребує ринкових аргументів і не перевіряє їх.
  - Немає медіани, статус `insufficient_data` або відсутні ринкові дані за ціни `None` — `not_enough_data`, `reason="no_sale_price"`. Некоректні значення — `ValueError`.
  - Комісія — фіксована сума за одиницю; продається лише вся партія.
  - Виручка = ціна × `quantity`; прибуток = виручка − комісії − витрати продажу − собівартість лота.
  - Маржа = прибуток / повна виручка × 100 %; ROI = прибуток / `total_landed_minor` × 100 %. Обидва ROUND_HALF_UP до 2 знаків.
  - Ціна беззбитковості за одиницю = ⌈(собівартість + витрати продажу) / кількість⌉ + комісія за одиницю (округлення вгору).
- Валюти: продаж має збігатися з собівартістю; медіана — з продажем; конвертації немає.
- Формула результату: `formula_version = "profit-v1"`.
- Тести: `tests/test_profit.py` — 47 нових; повний набір 282 OK.

## F011 — оцінка угоди (`deal_score`)

- `compute_deal_score(*, savings, market, offer, as_of, target_size_key=None)` (`app/deal_score.py`): чиста детермінована функція без БД і мережі.
  - Вигода: `savings["saving_percent"]` з F009; ≤ 0 → 0, ≥ 15 → 45, між ними лінійно. Відсутня — компонент `missing`.
  - Стан: `new` 25, `used_inspected` 18, `unknown` — відсутній; `retreaded` — 0 і мітка `WEAK`; `carcass_only` — `AVOID`; `used_uninspected` — `REQUIRES_INSPECTION`.
  - Сумісність: `target_size_key` відсутній — відсутній компонент; збіг — 15; невідповідність — `AVOID`.
  - Ринкові дані (F008 після фільтрації): normal — 15; low — 8 із 15 з довірою low; insufficient — відсутній.
  - Нормалізація: `score = round_half_up(sum(points) * 100 / sum(available_max))`; `coverage_percent` = сума максимумів доступних компонентів.
  - Обмеження: покриття < 70 або довіра low — максимум 69.
  - Пріоритет hard-stop: `AVOID` > `REQUIRES_INSPECTION` > `WEAK`.
- `save_deal_analysis(conn, *, offer_id, result, created_at) -> int`: записує результат у `deal_analyses` (міграція 5). Персональні дані продавців і `raw_json` не записуються.
- Формула: `formula_version = "deal-score-v1"`.
- Тести: `tests/test_deal_score.py` — 50 нових (включно з виправленням `price_is_per="set"`). Повний набір 332 OK.
- `price_is_per="set"`: без приведення до ціни за одиницю повертає `status="not_scored"`, `score=None`. Hard-stop зберігається: `label` і `hard_stop` = `AVOID` / `REQUIRES_INSPECTION` / `WEAK`; `INSUFFICIENT_DATA` лише без hard-stop.
