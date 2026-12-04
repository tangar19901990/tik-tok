import sqlite3
from datetime import datetime, timezone
from pathlib import Path

Migration = tuple[int, str, tuple[str, ...]]

MIGRATIONS: tuple[Migration, ...] = ()

_CREATE_SCHEMA_MIGRATIONS = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
)
"""


def connect(path):
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _utc_now():
    return datetime.now(timezone.utc)


def _has_schema_migrations(conn):
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
    ).fetchone()
    return row is not None


def _applied_versions(conn):
    return {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}


def _backup_before_change(conn, db_path):
    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(exist_ok=True)
    stamp = _utc_now().strftime("%Y%m%dT%H%M%S%fZ")
    target = backup_dir / f"{db_path.stem}.pre-migration-{stamp}{db_path.suffix}"
    destination = sqlite3.connect(target)
    try:
        conn.backup(destination)
    finally:
        destination.close()
    return target


def _apply(conn, migration):
    version, name, statements = migration
    conn.execute("BEGIN IMMEDIATE")
    try:
        already_applied = conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version = ?", (version,)
        ).fetchone()
        if already_applied is not None:
            conn.execute("COMMIT")
            return False
        for statement in statements:
            conn.execute(statement)
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (version, name, _utc_now().isoformat(timespec="seconds")),
        )
        conn.execute("COMMIT")
        return True
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def init_db(path, migrations=MIGRATIONS):
    db_path = Path(path)
    has_data = db_path.exists() and db_path.stat().st_size > 0
    ordered = sorted(migrations, key=lambda migration: migration[0])
    conn = connect(db_path)
    try:
        has_table = _has_schema_migrations(conn)
        applied = _applied_versions(conn) if has_table else set()
        needs_change = not has_table or any(m[0] not in applied for m in ordered)
        if has_data and needs_change:
            _backup_before_change(conn, db_path)
        conn.execute(_CREATE_SCHEMA_MIGRATIONS)
        applied_now = []
        for migration in ordered:
            if _apply(conn, migration):
                applied_now.append(migration[0])
        return applied_now
    finally:
        conn.close()
