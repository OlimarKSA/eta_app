import html
import re

# Matches valid Oracle identifiers: letter/underscore start, then alphanum/$/#
_SAFE_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_$#]{0,128}$")

# Safe values for ONLN / STANDBY IN (...) clauses
_SAFE_IN_VALUES = frozenset({"0", "1", "0,1"})

# Safe LIKE pattern: letters, digits, spaces, %, _
_SAFE_LIKE = re.compile(r"^[A-Za-z0-9%_ -]*$")


def sanitize(value) -> str:
    """HTML-escape a value for safe output in templates."""
    if value is None:
        return ""
    return html.escape(str(value))


def validate_identifier(name: str) -> str:
    """
    Raise ValueError if *name* is not a safe Oracle identifier.
    Returns the upper-cased name for use in SQL.
    """
    if not _SAFE_IDENTIFIER.match(name):
        raise ValueError(f"Unsafe identifier: {name!r}")
    return name.upper()


def validate_like(value: str, default: str = "%") -> str:
    """Return *value* if it is safe for a LIKE clause, else *default*."""
    if _SAFE_LIKE.match(value):
        return value
    return default


def validate_in_flag(value: str, default: str = "0,1") -> str:
    """Return *value* if it is one of '0', '1', '0,1', else *default*."""
    return value if value in _SAFE_IN_VALUES else default
