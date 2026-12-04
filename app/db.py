import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.offer_keys import backfill_offer_keys, backfill_source_keys

Migration = tuple[int, str, tuple[str, ...]]

_CREATE_SETTINGS = (
    "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)",
)

_CREATE_IMPORTS_AND_OFFERS = (
    """
    CREATE TABLE imports (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('csv', 'manual')),
        filename TEXT,
        checksum TEXT,
        source_name TEXT NOT NULL,
        encoding TEXT,
        delimiter TEXT,
        mapping_json TEXT,
        rows_total INTEGER NOT NULL DEFAULT 0,
        rows_imported INTEGER NOT NULL DEFAULT 0,
        rows_possible_duplicate INTEGER NOT NULL DEFAULT 0,
        rows_duplicate INTEGER NOT NULL DEFAULT 0,
        rows_error INTEGER NOT NULL DEFAULT 0,
        report_json TEXT,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE offers (
        id INTEGER PRIMARY KEY,
        import_id INTEGER NOT NULL REFERENCES imports (id),
        source_row_number INTEGER NOT NULL,
        source_name TEXT NOT NULL,
        source_listing_id TEXT,
        source_url TEXT,
        title_raw TEXT,
        brand TEXT,
        model TEXT,
        size_raw TEXT NOT NULL,
        size_normalized TEXT NOT NULL,
        condition TEXT NOT NULL CHECK (condition IN (
            'new', 'used_inspected', 'used_uninspected', 'retreaded', 'carcass_only', 'unknown'
        )),
        price_minor INTEGER NOT NULL CHECK (price_minor > 0),
        currency TEXT NOT NULL CHECK (currency IN ('UAH', 'USD', 'EUR')),
        quantity INTEGER NOT NULL CHECK (quantity > 0),
        price_is_per TEXT NOT NULL DEFAULT 'unit' CHECK (price_is_per IN ('unit', 'set')),
        raw_json TEXT NOT NULL,
        duplicate_status TEXT NOT NULL DEFAULT 'none' CHECK (duplicate_status IN ('none', 'possible')),
        duplicate_of_id INTEGER REFERENCES offers (id),
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX idx_offers_size_condition ON offers (size_normalized, condition)",
    "CREATE INDEX idx_offers_listing ON offers (source_name, source_listing_id)",
    "CREATE INDEX idx_offers_url ON offers (source_name, source_url)",
    "CREATE INDEX idx_offers_import ON offers (import_id)",
    "CREATE INDEX idx_offers_possible ON offers (size_normalized, condition, price_minor, currency, quantity)",
)

_ADD_OFFER_KEYS = (
    "ALTER TABLE offers ADD COLUMN width_mm INTEGER",
    "ALTER TABLE offers ADD COLUMN aspect INTEGER",
    "ALTER TABLE offers ADD COLUMN rim REAL",
    "ALTER TABLE offers ADD COLUMN size_suffix TEXT",
    "ALTER TABLE offers ADD COLUMN size_key TEXT",
    "ALTER TABLE offers ADD COLUMN load_index TEXT",
    "ALTER TABLE offers ADD COLUMN speed_index TEXT",
    "ALTER TABLE offers ADD COLUMN brand_raw TEXT",
    "ALTER TABLE offers ADD COLUMN brand_key TEXT",
    "ALTER TABLE offers ADD COLUMN model_raw TEXT",
    "ALTER TABLE offers ADD COLUMN model_key TEXT",
    "CREATE INDEX idx_offers_size_brand_model ON offers (size_key, brand_key, model_key)",
    "CREATE INDEX idx_offers_width_aspect_rim ON offers (width_mm, aspect, rim)",
)

_ADD_SEARCH_INDEXES = (
    "ALTER TABLE offers ADD COLUMN source_key TEXT",
    "CREATE INDEX idx_offers_size_condition_price ON offers (size_key, condition, price_minor)",
    "CREATE INDEX idx_offers_brand_model_price ON offers (brand_key, model_key, price_minor)",
    "CREATE INDEX idx_offers_source_key_price ON offers (source_key, price_minor)",
)

_CREATE_DEAL_ANALYSES = (
    """
    CREATE TABLE deal_analyses (
        id INTEGER PRIMARY KEY,
        offer_id INTEGER NOT NULL REFERENCES offers (id),
        created_at TEXT NOT NULL,
        as_of TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('scored', 'not_scored')),
        score INTEGER CHECK (score IS NULL OR score BETWEEN 0 AND 100),
        label TEXT NOT NULL CHECK (label IN (
            'EXCELLENT_DEAL', 'GOOD_DEAL', 'FAIR', 'WEAK',
            'REQUIRES_INSPECTION', 'AVOID', 'INSUFFICIENT_DATA'
        )),
        hard_stop TEXT CHECK (hard_stop IS NULL OR hard_stop IN ('AVOID', 'REQUIRES_INSPECTION', 'WEAK')),
        coverage_percent REAL NOT NULL,
        confidence TEXT CHECK (confidence IS NULL OR confidence IN ('high', 'low')),
        components_json TEXT NOT NULL,
        reasons_json TEXT NOT NULL,
        formula_version TEXT NOT NULL,
        inputs_json TEXT NOT NULL
    )
    """,
    "CREATE INDEX idx_deal_analyses_offer ON deal_analyses (offer_id, created_at)",
)

MIGRATIONS: tuple[Migration, ...] = (
    (1, "create_settings", _CREATE_SETTINGS),
    (2, "create_imports_and_offers", _CREATE_IMPORTS_AND_OFFERS),
    (3, "add_offer_keys", _ADD_OFFER_KEYS),
    (4, "add_search_indexes", _ADD_SEARCH_INDEXES),
    (5, "create_deal_analyses", _CREATE_DEAL_ANALYSES),
)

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


def _has_column(conn, table, column):
    return any(row[1] == column for row in conn.execute(f"PRAGMA table_info({table})"))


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
        if _has_column(conn, "offers", "size_key"):
            backfill_offer_keys(conn)
        if _has_column(conn, "offers", "source_key"):
            backfill_source_keys(conn)
        return applied_now
    finally:
        conn.close()
