import sqlite3
from datetime import datetime, timezone
from pathlib import Path

Migration = tuple[int, str, tuple[str, ...]]

_CREATE_SETTINGS = (
    "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)",
)

MIGRATIONS: tuple[Migration, ...] = ((1, "create_settings", _CREATE_SETTINGS),)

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


def backup_db(path, backup_dir=None, label="manual"):
    db_path = Path(path)
    if not db_path.is_file():
        raise FileNotFoundError(f"Database not found: {db_path}")
    target_dir = Path(backup_dir) if backup_dir is not None else db_path.parent / "backups"
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = _utc_now().strftime("%Y%m%dT%H%M%S%fZ")
    target = target_dir / f"{db_path.stem}.{label}-{stamp}{db_path.suffix}"
    source = sqlite3.connect(db_path)
    try:
        destination = sqlite3.connect(target)
        try:
            source.backup(destination)
            integrity = destination.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            destination.close()
    finally:
        source.close()
    if integrity != "ok":
        target.unlink()
        raise sqlite3.DatabaseError(f"Backup integrity check failed: {integrity}")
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
            backup_db(db_path, label="pre-migration")
        conn.execute(_CREATE_SCHEMA_MIGRATIONS)
        applied_now = []
        for migration in ordered:
            if _apply(conn, migration):
                applied_now.append(migration[0])
        return applied_now
    finally:
        conn.close()
