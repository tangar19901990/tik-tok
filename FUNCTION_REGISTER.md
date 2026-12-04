# FUNCTION REGISTER — GT TIRES HUNTER V1

Статусы: `planned` · `in_progress` · `implemented` (тесты пройдены) · `blocked`.

| ID | Функция | Модуль | Зависимости | Статус | Тесты |
|----|---------|--------|-------------|--------|-------|
| F001 | `init_db` + `schema_migrations` | `app/db.py` | стандартная библиотека `sqlite3` | implemented | `tests/test_db.py` — 10 тестов OK |
| F002 | `backup_db` | `app/db.py` | стандартная библиотека `sqlite3` (F001) | implemented | `tests/test_backup.py` — 6 тестов OK |

## F001 — `init_db` + `schema_migrations`

- `connect(path)` — соединение с `isolation_level=None` и `PRAGMA foreign_keys = ON`.
- `init_db(path, migrations=MIGRATIONS)` — возвращает список версий, применённых при этом вызове.
  - Если есть ожидающие миграции или таблица `schema_migrations` отсутствует у непустой БД, перед изменениями схемы создаётся резервная копия через `backup_db(label="pre-migration")`.
  - Таблица `schema_migrations(version, name, applied_at)` создаётся при первом запуске.
  - Каждая миграция выполняется в собственной транзакции `BEGIN IMMEDIATE`: проверка версии, SQL-операторы и запись версии — в одной транзакции; при ошибке — `ROLLBACK`.
  - `executescript` не используется.
- `MIGRATIONS` — пустой кортеж. Фиктивных миграций нет.

## F002 — `backup_db`

- `backup_db(path, backup_dir=None, label="manual")` — копия через SQLite Backup API в `backups/<имя>.<label>-<UTC>.db` рядом с БД (или в `backup_dir`).
  - Бросает `FileNotFoundError`, если БД не существует, и ничего не создаёт.
  - После копирования выполняет `PRAGMA integrity_check` над копией; при ошибке копия удаляется и бросается `sqlite3.DatabaseError`.
  - Возвращает `Path` созданной копии.
- `init_db` использует эту функцию для резервирования перед миграциями.
- Экспорт и восстановление из копии не входят в F002.
