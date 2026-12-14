"""Plain formatting of sizes, shared by the notes checks and the terminal (pure, no imports)."""

_MB = 1024 * 1024


def format_megabytes(size_bytes: int) -> str:
    return f"{size_bytes / _MB:.1f} MB"


def format_size(size_bytes: int) -> str:
    """A file's size for its detail line: megabytes with one decimal, or whole kilobytes for
    a file under a tenth of a megabyte, which would otherwise read "0.0 MB"."""
    if size_bytes * 10 >= _MB:
        return format_megabytes(size_bytes)
    kilobytes = round(size_bytes / 1024)
    return f"{max(kilobytes, 1 if size_bytes else 0)} KB"
