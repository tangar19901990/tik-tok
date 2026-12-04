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
