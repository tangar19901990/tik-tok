# CHANGELOG — GT TIRES HUNTER V1

Фиксируются только проверенные изменения.

## [Unreleased]

### F001 — `init_db` + `schema_migrations` (implemented)
- Добавлены `app/db.py`, `app/__init__.py`, `tests/__init__.py`, `tests/test_db.py`.
- Реализованы подключение с `PRAGMA foreign_keys = ON`, таблица `schema_migrations`, применение миграций в транзакциях `BEGIN IMMEDIATE` и откат при ошибке.
- Перед изменением схемы существующей непустой БД создаётся резервная копия через SQLite Backup API.
- Тесты: `C:\Users\1\GT_TIRES_HUNTER\.venv\Scripts\python.exe -B -m unittest discover -s tests -t . -v` — 10 тестов, OK.
