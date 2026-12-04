# CHANGELOG — GT TIRES HUNTER V1

Фиксируются только проверенные изменения.

## [Unreleased]

### F001 — `init_db` + `schema_migrations` (implemented)
- Добавлены `app/db.py`, `app/__init__.py`, `tests/__init__.py`, `tests/test_db.py`.
- Реализованы подключение с `PRAGMA foreign_keys = ON`, таблица `schema_migrations`, применение миграций в транзакциях `BEGIN IMMEDIATE` и откат при ошибке.
- Перед изменением схемы существующей непустой БД создаётся резервная копия через SQLite Backup API.
- Тесты: `C:\Users\1\GT_TIRES_HUNTER\.venv\Scripts\python.exe -B -m unittest discover -s tests -t . -v` — 10 тестов, OK.

### F002 — `backup_db` (implemented)
- Добавлена `backup_db` в `app/db.py`: копия через SQLite Backup API с проверкой `PRAGMA integrity_check`.
- Резервирование в `init_db` переведено на `backup_db(label="pre-migration")`; поведение и имена файлов сохранены.
- Добавлены `tests/test_backup.py` (6 тестов).
- Полный набор: 16 тестов, OK.

### F003 — `get_setting` / `set_setting` (implemented)
- Добавлена миграция 1 `create_settings` (таблица `settings`) в `app/db.py`.
- Добавлены `app/settings.py` (`get_setting`, `set_setting`, значения по умолчанию и проверка ключей и значений) и `tests/test_settings.py` (8 тестов).
- Полный набор: 24 теста, OK.

### F004 — i18n RU/UA (implemented)
- Добавлены `app/i18n.py`, каталоги `app/locales/uk.json` и `app/locales/ru.json` (одинаковый набор из 10 ключей).
- Реализованы `get_text`, `get_ui_text` (язык из `ui_language`, F003), `find_missing_keys`, `check_locales`.
- Добавлены `tests/test_i18n.py` (15 тестов, включая проверку валидации каталога и отсутствия фолбэка между языками).
- Исправлено: значения из одних пробелов теперь отклоняются `load_catalog` (проверка через `strip()`).
- Полный набор: 39 тестов, OK. F001–F003 не изменялись.

### F005 — импорт товаров (implemented)
- Миграция 2 `create_imports_and_offers` в `app/db.py` (таблицы `imports`, `offers`, индексы). Добавлена в `MIGRATIONS`; `init_db` создаёт резервную копию существующей БД перед миграцией.
- Добавлены `app/tire_size.py` (`parse_tire_size`), `app/offer_validation.py` (`validate_offer`, парсеры цены, количества, валюты, стана, URL), `app/offers.py` (`store_offer`, `add_manual_offer`, `find_offers`), `app/imports.py` (`preview_csv_import`, `commit_csv_import`).
- Превью не записывает данные; фиксация проверяет контрольную сумму файла и создаёт резервную копию `pre-import`.
- Частичный импорт: валидные строки сохраняются, невалидные пропускаются с отчётом по каждой строке.
- Точные дубликаты не вставляются и отмечаются в отчёте; возможные дубликаты из другого источника вставляются с флагом `possible`.
- Тесты: `tests/test_tire_size.py` (6), `tests/test_offer_validation.py` (16), `tests/test_offers.py` (10), `tests/test_imports.py` (23) — всего 55 новых.
- Полный набор: 94 теста, OK. F001–F004 тесты проходят без изменений.
- Исправлений в F001–F004 код не требовал; изменена только строка `MIGRATIONS` в `app/db.py` (добавлена миграция 2).

### F006 — нормализация розмірів, брендів і моделей (implemented)
- Миграция 3 `add_offer_keys` в `app/db.py`: ключевые колонки и индексы; перед ней резервная копия `pre-migration`.
- Добавлены `app/normalization.py` (бренд и модель), `app/offer_keys.py` (безопасный бекфіл существующих строк). Изменены `app/tire_size.py` (`parse_tire_size_parts`), `app/offer_validation.py`, `app/offers.py`.
- Возможные дубликаты сравниваются по нормализованным ключам; при отсутствии бренда или модели не проверяются (строже F005).
- Точные дубликаты и поведение CSV/ручного ввода не изменены.
- Тесты: `tests/test_tire_size.py` (11), `tests/test_normalization.py` (10), `tests/test_offer_keys.py` (7), `tests/test_offers.py` (+14 новых; ожидаемые списки миграций обновлены до `[1, 2, 3]` и `[2, 3]`).
- Полный набор: 130 тестов, OK.

### F007 — пошук і фільтрація пропозицій (implemented)
- Миграция 4 `add_search_indexes` в `app/db.py`: колонка `offers.source_key`, индексы `(size_key, condition, price_minor)`, `(brand_key, model_key, price_minor)`, `(source_key, price_minor)`. Перед миграцией резервная копия `pre-migration`.
- Бекфіл `backfill_source_keys` (`app/offer_keys.py`): заполняет `source_key` для существующих строк; `source_name` не меняется. Повторный `init_db` данные не меняет.
- `normalize_source_key` (`app/normalization.py`): пробелы схлопываются, `casefold()`; работает для кириллицы и латиницы. `source_key` заполняется при записи (CSV и ручной ввод).
- Добавлен `app/search.py`: `parse_search_params`, `build_where`, `search_offers`, `format_price`. Возвращает `total`, `page`, `page_size`, `items` с оригинальными `source_name`, `brand_raw`, `model_raw`, `title_raw`.
- Правила: валюта при фильтре цены — `default_currency` из F003, если `currency` не задана (без конвертации); `hide_possible=true` скрывает `duplicate_status='possible'`; рядки без `size_key` исключаются только из поиска по размеру; пагинация 50 по умолчанию, максимум 200; сортировка `price_asc` / `price_desc`; поставщик — точное совпадение без учёта регистра и лишних пробелов.
- `find_offers` не изменён.
- Тесты: `tests/test_search.py` (44 новых); в `tests/test_offers.py` и `tests/test_offer_keys.py` обновлены ожидаемые списки миграций (`[1, 2, 3, 4]`, `[2, 3, 4]`, `[3, 4]`).
- Полный набор: 174 теста, OK.
- `EXPLAIN QUERY PLAN` подтверждает использование индексов для поиска по размеру, бренду и поставщику.

### F008 — ринкова статистика (implemented)
- Добавлен `app/market_stats.py`: `compute_market_stats`, `percentile`, `classify_sample`, `load_market_rows`. Миграция не добавлялась.
- Квартилі з лінійною інтерполяцією; вибірка менше 3 не дає діапазону; 3–4 — низька довіра; 5 і більше — нормальна.
- Нові й б/в не змішуються. Пропозиції старші за 30 днів (за `created_at`) виключаються з причиною `stale`.
- Тести: `tests/test_market_stats.py` (23 нових). Повний набір: 197 тестів, OK.
- Резервна позначка перед змінами: локальний тег `checkpoint-before-f008` на `27641d3` (не відправлявся на remote).

### F009 — собівартість і економія (implemented)
- Додано `app/landed_cost.py`: `calculate_landed_cost` (повна собівартість, собівартість за одиницю, ROUND_HALF_UP) і `calculate_savings` (економія як оцінка відносно медіани F008).
- Режим тільки без ПДВ. Режим `with_vat` повертає помилку «не реалізовано». Податкових коригувань немає.
- Невідомі витрати (`None`) не замінюються нулем: результат неповний, економія не рахується.
- Валюти перевіряються окремо на належність до `ALLOWED_CURRENCIES`, потім на рівність; конвертації немає.
- `market_status` приймає тільки `insufficient_data`, `low_confidence`, `normal`. Медіана і собівартість за одиницю: `None` дають `not_enough_data`, некоректні значення дають помилку валідації.
- Єдина структура результату з явними `None`. Причини `not_enough_data`: `incomplete_landed_cost`, `no_market_median`, `insufficient_market_data`.
- Прибуток, ROI, deal score і `non_recoverable_tax` не входять у функцію.
- Тести: `tests/test_landed_cost.py` (38 нових). Повний набір: 235 тестів, OK (запуск через `.venv`).
- Резервна позначка перед змінами: локальний тег `checkpoint-before-f009` на `86360b4`.

### F010 — прибуток, ROI, маржа, ціна беззбитковості (implemented)
- Додано `app/profit.py`: `calculate_profit` (чистий прибуток, ROI, маржа, ціна беззбитковості за одиницю).
- Ціна продажу за замовчуванням — медіана F008; ручна ціна не потребує ринкових даних. Відсутня медіана дає `not_enough_data` з причиною `no_sale_price`, а не помилку.
- Комісія — фіксована сума за одиницю; продається лише вся партія; валюти не конвертуються.
- Тести: `tests/test_profit.py` (47 нових). Повний набір: 282 тести, OK.

### F011 — оцінка угоди `deal_score` (implemented)
- Додано `app/deal_score.py`: `compute_deal_score` (чиста функція) і `save_deal_analysis` (окреме збереження історії).
- Додано міграцію 5 `create_deal_analyses` у `app/db.py`: таблиця `deal_analyses`. Міграції 1–4 не змінено.
- Оновлено очікувані списки застосованих міграцій у `tests/test_offers.py`, `tests/test_offer_keys.py`, `tests/test_search.py`: тепер додається `5`. Поведінка не змінилася.
- Тести: `tests/test_deal_score.py` (41 новий). Повний набір: 323 тести, OK.
