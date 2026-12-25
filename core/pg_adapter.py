"""Dual-backend storage adapter preparing Golden Hour Bid for managed PostgreSQL scaling.

- Default (single-instance Railway persistent volume): SQLite WAL (`GHB_DB_PATH`)
- High-concurrency / multi-replica enterprise scale: Managed PostgreSQL (`GHB_DATABASE_URL=postgresql://...`)
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any, Iterator

from core import db


def get_database_url() -> str:
    """Return configured PostgreSQL DSN from GHB_DATABASE_URL or DATABASE_URL if set."""
    return (os.environ.get("GHB_DATABASE_URL") or "").strip()


def is_postgres_configured() -> bool:
    url = get_database_url().lower()
    return url.startswith(("postgres://", "postgresql://"))


def get_storage_backend_info() -> dict[str, Any]:
    """Return human-readable backend status for Company Profile diagnostics."""
    if is_postgres_configured():
        try:
            import psycopg  # noqa: F401

            driver_ok = True
        except ImportError:
            driver_ok = False
        return {
            "backend": "postgresql",
            "label": "PostgreSQL (Managed)" if driver_ok else "PostgreSQL DSN set (install psycopg[binary])",
            "driver_ready": driver_ok,
            "target": "GHB_DATABASE_URL",
        }
    return {
        "backend": "sqlite_wal",
        "label": "SQLite WAL (Persistent Volume)",
        "driver_ready": True,
        "target": str(db.resolve_db_path()),
    }


@contextmanager
def get_postgres_connection() -> Iterator[Any]:
    """Yield a psycopg connection with dict_row factory when GHB_DATABASE_URL is configured."""
    dsn = get_database_url()
    if not dsn:
        raise RuntimeError("GHB_DATABASE_URL is not configured.")
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise RuntimeError("Install psycopg[binary]>=3.2.0 to connect to managed PostgreSQL.") from exc

    conn = psycopg.connect(dsn, row_factory=dict_row)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
