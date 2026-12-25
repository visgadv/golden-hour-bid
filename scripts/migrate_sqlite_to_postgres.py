#!/usr/bin/env python3
"""Idempotent CLI migrator: SQLite WAL (/data/golden_hour_bid.db) -> Managed PostgreSQL (GHB_DATABASE_URL).

Usage:
    GHB_DB_PATH=/data/golden_hour_bid.db GHB_DATABASE_URL=postgresql://... python scripts/migrate_sqlite_to_postgres.py
"""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_FILE = ROOT / "migrations" / "postgres_schema.sql"


def migrate(sqlite_path: str, pg_dsn: str) -> dict[str, int]:
    try:
        import psycopg
    except ImportError as exc:
        raise SystemExit("Install psycopg[binary]>=3.2.0 before running PostgreSQL migration.") from exc

    sq = sqlite3.connect(sqlite_path)
    sq.row_factory = sqlite3.Row
    pg = psycopg.connect(pg_dsn)
    counts: dict[str, int] = {}

    try:
        with pg.cursor() as cur:
            cur.execute(SCHEMA_FILE.read_text(encoding="utf-8"))

            ordered_tables = [
                "company_profile",
                "workspace_subscriptions",
                "workspace_users",
                "opportunities",
                "bid_scorecards",
                "pricing_lines",
                "compliance_items",
                "teaming_partners",
                "teaming_deals",
                "past_performance",
                "proposal_drafts",
                "agency_spend_history",
                "audit_logs",
            ]

            for table in ordered_tables:
                rows = sq.execute(f"SELECT * FROM {table}").fetchall()
                counts[table] = 0
                if not rows:
                    continue
                cols = list(rows[0].keys())
                placeholders = ", ".join(["%s"] * len(cols))
                col_list = ", ".join(cols)
                sql = f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) ON CONFLICT DO NOTHING"
                for r in rows:
                    vals = [bool(r[c]) if (table == "workspace_users" and c == "is_active") else r[c] for c in cols]
                    cur.execute(sql, vals)
                    counts[table] += 1

            # Resync BIGSERIAL sequences after explicit ID inserts
            for seq_table in [
                "opportunities",
                "pricing_lines",
                "compliance_items",
                "teaming_partners",
                "teaming_deals",
                "past_performance",
                "proposal_drafts",
                "agency_spend_history",
                "audit_logs",
                "workspace_users",
            ]:
                cur.execute(
                    f"SELECT setval(pg_get_serial_sequence('{seq_table}', 'id'), COALESCE((SELECT MAX(id) FROM {seq_table}), 1), true)"
                )

        pg.commit()
    except Exception:
        pg.rollback()
        raise
    finally:
        sq.close()
        pg.close()

    return counts


if __name__ == "__main__":
    src = os.environ.get("GHB_DB_PATH", str(ROOT / "golden_hour_bid.db"))
    dsn = os.environ.get("GHB_DATABASE_URL", "").strip()
    if not dsn:
        sys.exit("Set GHB_DATABASE_URL=postgresql://... to run migration.")
    migrated = migrate(src, dsn)
    print("Migration complete:", migrated)
