"""Safe absolute paths for FFmpeg filter arguments (ass=, drawtext=textfile=)."""
from pathlib import Path


def ff_path(path) -> str:
    """Return a filtergraph-safe absolute path.

    Inside single quotes in a filtergraph, ':' and '/' are literal.
    Do not backslash-escape them there: that would insert literal backslashes.
    """
    resolved = str(Path(path).resolve()).replace("\\", "/")
    if "'" in resolved:
        raise ValueError(f"Path contains a quote, unsupported in filtergraph: {resolved}")
    return resolved
