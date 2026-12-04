# FUNCTION REGISTER — GT TIRES HUNTER V1

Статусы: `planned` · `in_progress` · `implemented` (тесты пройдены) · `blocked`.

| ID | Функция | Модуль | Зависимости | Статус | Тесты |
|----|---------|--------|-------------|--------|-------|
| F001 | `init_db` + `schema_migrations` | `app/db.py` | стандартная библиотека `sqlite3` | implemented | `tests/test_db.py` — 10 тестов OK |
| F002 | `backup_db` | `app/db.py` | стандартная библиотека `sqlite3` (F001) | implemented | `tests/test_backup.py` — 6 тестов OK |
| F003 | `get_setting` / `set_setting` | `app/settings.py`, миграция 1 в `app/db.py` | `sqlite3` (F001) | implemented | `tests/test_settings.py` — 8 тестов OK |
| F004 | i18n RU/UA: `get_text`, `get_ui_text`, проверки ключей | `app/i18n.py`, `app/locales/{uk,ru}.json` | F003 (`get_setting`) | implemented | `tests/test_i18n.py` — 15 тестов OK |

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
