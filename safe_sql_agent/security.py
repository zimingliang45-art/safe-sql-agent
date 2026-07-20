"""Security boundary for model-generated SQL.

The model is never allowed to execute SQL directly. Every statement passes
through this module and is executed with a SQLite authorizer as a second
defense layer.
"""

from dataclasses import dataclass
import re
import sqlite3
from typing import Any


class SQLSafetyError(ValueError):
    """Raised when a query is not permitted by the read-only policy."""


class ResultLimitExceeded(RuntimeError):
    """Raised when a query returns more rows than the application allows."""


@dataclass(frozen=True)
class QueryResult:
    columns: list[str]
    rows: list[tuple[Any, ...]]


_BLOCKED_WORDS = re.compile(
    r"\b(?:INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|"
    r"VACUUM|REINDEX|PRAGMA|GRANT|REVOKE|BEGIN|COMMIT|ROLLBACK)\b",
    re.IGNORECASE,
)
_BLOCKED_FUNCTIONS = re.compile(r"\b(?:load_extension|writefile)\s*\(", re.IGNORECASE)


def _mask_quoted_literals(sql: str) -> str:
    """Replace quoted literal contents while preserving SQL structure."""
    result: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(sql):
        char = sql[i]
        if quote is None and char in ("'", '"'):
            quote = char
            result.append(" ")
        elif quote is not None and char == quote:
            if i + 1 < len(sql) and sql[i + 1] == quote:
                result.extend((" ", " "))
                i += 1
            else:
                quote = None
                result.append(" ")
        elif quote is not None:
            result.append(" ")
        else:
            result.append(char)
        i += 1
    if quote is not None:
        raise SQLSafetyError("Unterminated quoted literal")
    return "".join(result)


def _has_multiple_statements(sql: str) -> bool:
    masked = _mask_quoted_literals(sql)
    semicolons = [index for index, char in enumerate(masked) if char == ";"]
    return len(semicolons) > 1 or (semicolons and masked[semicolons[0] + 1 :].strip())


def validate_read_only_sql(sql: str, *, max_length: int = 10_000) -> str:
    """Validate and normalize one read-only SELECT statement."""
    if not isinstance(sql, str) or not sql.strip():
        raise SQLSafetyError("SQL query cannot be empty")
    if len(sql) > max_length:
        raise SQLSafetyError("SQL query is too long")
    if "--" in sql or "/*" in sql or "*/" in sql:
        raise SQLSafetyError("SQL comments are not allowed")
    if _has_multiple_statements(sql):
        raise SQLSafetyError("Only one SQL statement is allowed")

    normalized = sql.strip().rstrip(";").strip()
    masked = _mask_quoted_literals(normalized)
    if not re.match(r"^SELECT\b", masked, re.IGNORECASE):
        raise SQLSafetyError("Only SELECT statements are allowed")
    if _BLOCKED_WORDS.search(masked) or _BLOCKED_FUNCTIONS.search(masked):
        raise SQLSafetyError("Query contains a blocked SQL operation")
    return normalized


def _read_only_authorizer(action: int, arg1: str | None, arg2: str | None, *_: str) -> int:
    blocked_actions = {
        getattr(sqlite3, name)
        for name in (
            "SQLITE_INSERT",
            "SQLITE_UPDATE",
            "SQLITE_DELETE",
            "SQLITE_CREATE_TABLE",
            "SQLITE_CREATE_INDEX",
            "SQLITE_CREATE_TRIGGER",
            "SQLITE_CREATE_VIEW",
            "SQLITE_DROP_TABLE",
            "SQLITE_DROP_INDEX",
            "SQLITE_DROP_TRIGGER",
            "SQLITE_DROP_VIEW",
            "SQLITE_ALTER_TABLE",
            "SQLITE_ATTACH",
            "SQLITE_DETACH",
            "SQLITE_PRAGMA",
            "SQLITE_TRANSACTION",
        )
        if hasattr(sqlite3, name)
    }
    if action in blocked_actions:
        return sqlite3.SQLITE_DENY
    if action == getattr(sqlite3, "SQLITE_FUNCTION", -1) and (arg2 or "").lower() == "load_extension":
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def execute_read_only(conn: sqlite3.Connection, sql: str, *, max_rows: int = 100) -> QueryResult:
    """Execute a validated query and enforce a result-row limit."""
    if max_rows < 1:
        raise ValueError("max_rows must be positive")
    safe_sql = validate_read_only_sql(sql)
    previous_authorizer = getattr(conn, "set_authorizer", None)
    if previous_authorizer is None:
        raise RuntimeError("SQLite connection does not support authorizers")
    conn.set_authorizer(_read_only_authorizer)
    try:
        cursor = conn.execute(safe_sql)
        rows = cursor.fetchmany(max_rows + 1)
        if len(rows) > max_rows:
            raise ResultLimitExceeded(f"Query returned more than {max_rows} rows")
        columns = [description[0] for description in (cursor.description or [])]
        return QueryResult(columns=columns, rows=rows)
    except sqlite3.DatabaseError as exc:
        raise SQLSafetyError(f"Database rejected the query: {exc}") from exc
    finally:
        conn.set_authorizer(None)
