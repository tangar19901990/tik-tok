# FUNCTION REGISTER — GT TIRES HUNTER V1

Статусы: `planned` · `in_progress` · `implemented` (тесты пройдены) · `blocked`.

| ID | Функция | Модуль | Зависимости | Статус | Тесты |
|----|---------|--------|-------------|--------|-------|
| F001 | `init_db` + `schema_migrations` | `app/db.py` | стандартная библиотека `sqlite3` | implemented | `tests/test_db.py` — 10 тестов OK |
| F002 | `backup_db` | `app/db.py` | стандартная библиотека `sqlite3` (F001) | implemented | `tests/test_backup.py` — 6 тестов OK |
| F003 | `get_setting` / `set_setting` | `app/settings.py`, миграция 1 в `app/db.py` | `sqlite3` (F001) | implemented | `tests/test_settings.py` — 8 тестов OK |
| F004 | i18n RU/UA: `get_text`, `get_ui_text`, проверки ключей | `app/i18n.py`, `app/locales/{uk,ru}.json` | F003 (`get_setting`) | implemented | `tests/test_i18n.py` — 15 тестов OK |
| F005 | Импорт товаров: CSV, ручной ввод, парсер размера, валидатор, дубликаты, превью | `app/tire_size.py`, `app/offer_validation.py`, `app/offers.py`, `app/imports.py`, миграция 2 в `app/db.py` | `sqlite3` (F001), `csv` (стандартная библиотека), F002 (`backup_db`) | implemented | `tests/test_tire_size.py` — 6; `tests/test_offer_validation.py` — 16; `tests/test_offers.py` — 10; `tests/test_imports.py` — 23 (всего 55) |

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
