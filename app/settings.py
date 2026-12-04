from datetime import datetime, timezone

_SETTINGS = {
    "ui_language": {"default": "ru", "allowed": ("ru", "uk")},
    "default_currency": {"default": "UAH", "allowed": ("UAH", "USD", "EUR")},
}


def _spec(key):
    if key not in _SETTINGS:
        raise ValueError(f"Unknown setting: {key!r}")
    return _SETTINGS[key]


def _validate(key, value):
    allowed = _spec(key)["allowed"]
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"Invalid value for {key!r}: {value!r}")
    return value


def get_setting(conn, key):
    spec = _spec(key)
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row is not None else spec["default"]


def set_setting(conn, key, value):
    _validate(key, value)
    conn.execute(
        "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (key, value, datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )
    return value
