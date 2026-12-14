"""Case history and admin statistics.

Storage:
    SQLite   (default) backend/data/cases.db - zero setup for local use.
    Postgres when DATABASE_URL is set (e.g. a free Neon database), so cases
             survive restarts and redeploys on hosts with a temporary disk
             such as Render's free plan.

All SQL here is written once with `?` placeholders and runs on both.
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config

SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  TEXT    NOT NULL,
    language    TEXT    NOT NULL,
    question    TEXT    NOT NULL,
    file_name   TEXT,
    answer_json TEXT    NOT NULL,
    crisis_type TEXT,
    urgency     TEXT,
    not_found   INTEGER NOT NULL DEFAULT 0,
    latency_ms  INTEGER,
    client_id   TEXT
)
"""

POSTGRES_SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    id          BIGSERIAL PRIMARY KEY,
    created_at  TEXT    NOT NULL,
    language    TEXT    NOT NULL,
    question    TEXT    NOT NULL,
    file_name   TEXT,
    answer_json TEXT    NOT NULL,
    crisis_type TEXT,
    urgency     TEXT,
    not_found   INTEGER NOT NULL DEFAULT 0,
    latency_ms  INTEGER,
    client_id   TEXT
)
"""

# Columns added after the first release; older databases are migrated on start-up.
MIGRATIONS = {
    "crisis_type": "ALTER TABLE cases ADD COLUMN crisis_type TEXT",
    "urgency": "ALTER TABLE cases ADD COLUMN urgency TEXT",
    "not_found": "ALTER TABLE cases ADD COLUMN not_found INTEGER NOT NULL DEFAULT 0",
    "latency_ms": "ALTER TABLE cases ADD COLUMN latency_ms INTEGER",
    # Owner of the case (random per-browser id). Rows from before this column
    # existed have no owner and are only visible on the admin dashboard.
    "client_id": "ALTER TABLE cases ADD COLUMN client_id TEXT",
}


def using_postgres() -> bool:
    return bool(config.DATABASE_URL)


class _Conn:
    """Tiny wrapper so the same SQL (with ? placeholders) runs on SQLite and Postgres."""

    def __init__(self, raw, postgres: bool):
        self.raw = raw
        self.postgres = postgres

    def execute(self, sql: str, params: tuple = ()):
        if self.postgres:
            sql = sql.replace("?", "%s")
        return self.raw.execute(sql, params)


@contextmanager
def _connect(path: Path | None = None):
    """Open a connection, commit on success, roll back on error, always close."""
    if using_postgres():
        import psycopg
        from psycopg.rows import dict_row

        raw = psycopg.connect(config.DATABASE_URL, row_factory=dict_row, connect_timeout=15)
        conn = _Conn(raw, postgres=True)
    else:
        path = path or config.DB_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = sqlite3.connect(path)
        raw.row_factory = sqlite3.Row
        conn = _Conn(raw, postgres=False)
    try:
        yield conn
        raw.commit()
    except Exception:
        raw.rollback()
        raise
    finally:
        raw.close()


def _columns(conn: _Conn) -> set[str]:
    if conn.postgres:
        rows = conn.execute(
            "SELECT column_name AS name FROM information_schema.columns "
            "WHERE table_name = 'cases' AND table_schema = current_schema()"
        ).fetchall()
    else:
        rows = conn.execute("PRAGMA table_info(cases)").fetchall()
    return {row["name"] for row in rows}


def init_db() -> None:
    with _connect() as conn:
        conn.execute(POSTGRES_SCHEMA if conn.postgres else SQLITE_SCHEMA)
        existing = _columns(conn)
        for column, sql in MIGRATIONS.items():
            if column not in existing:
                conn.execute(sql)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_cases_client ON cases (client_id, id)")
        # Back-fill denormalised columns for rows written by the first release.
        for row in conn.execute("SELECT id, answer_json FROM cases WHERE crisis_type IS NULL").fetchall():
            answer = json.loads(row["answer_json"])
            conn.execute(
                "UPDATE cases SET crisis_type = ?, urgency = ?, not_found = ? WHERE id = ?",
                (answer.get("crisis_type"), answer.get("urgency"), int(bool(answer.get("not_found"))), row["id"]),
            )


def save_case(
    language: str,
    question: str,
    file_name: str | None,
    answer: dict,
    latency_ms: int | None = None,
    client_id: str | None = None,
) -> int:
    sql = (
        "INSERT INTO cases (created_at, language, question, file_name, answer_json, "
        "crisis_type, urgency, not_found, latency_ms, client_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    )
    params = (
        datetime.now(timezone.utc).isoformat(timespec="seconds"),
        language,
        question,
        file_name,
        json.dumps(answer, ensure_ascii=False),
        answer.get("crisis_type"),
        answer.get("urgency"),
        int(bool(answer.get("not_found"))),
        latency_ms,
        client_id,
    )
    with _connect() as conn:
        if conn.postgres:
            return int(conn.execute(sql + " RETURNING id", params).fetchone()["id"])
        return int(conn.execute(sql, params).lastrowid)


def _row_to_case(row, full: bool) -> dict:
    case = {
        "id": row["id"],
        "created_at": row["created_at"],
        "language": row["language"],
        "question": row["question"],
        "file_name": row["file_name"],
        "crisis_type": row["crisis_type"],
        "urgency": row["urgency"],
        "not_found": bool(row["not_found"]),
        "latency_ms": row["latency_ms"],
    }
    if full:
        case["answer"] = json.loads(row["answer_json"])
    return case


def list_cases(limit: int = 20, client_id: str | None = None) -> list[dict]:
    """Newest cases first. With client_id, only that browser's cases (admin passes None)."""
    with _connect() as conn:
        if client_id is None:
            rows = conn.execute("SELECT * FROM cases ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM cases WHERE client_id = ? ORDER BY id DESC LIMIT ?", (client_id, limit)
            ).fetchall()
    return [_row_to_case(r, full=False) for r in rows]


def get_case(case_id: int, client_id: str | None = None) -> dict | None:
    with _connect() as conn:
        if client_id is None:
            row = conn.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM cases WHERE id = ? AND client_id = ?", (case_id, client_id)
            ).fetchone()
    return _row_to_case(row, full=True) if row else None


def delete_case(case_id: int) -> bool:
    with _connect() as conn:
        return conn.execute("DELETE FROM cases WHERE id = ?", (case_id,)).rowcount > 0


def _percentile(values: list[int], pct: float) -> int | None:
    if not values:
        return None
    values = sorted(values)
    index = min(len(values) - 1, max(0, round(pct / 100 * (len(values) - 1))))
    return values[index]


# Fixed set of groupable columns (never user input), safe to put in SQL.
_COUNT_COLUMNS = {"crisis_type", "urgency", "language"}


def _counts(conn: _Conn, column: str) -> list[dict]:
    assert column in _COUNT_COLUMNS
    rows = conn.execute(
        f"SELECT COALESCE({column}, 'unknown') AS key, COUNT(*) AS count "
        f"FROM cases GROUP BY COALESCE({column}, 'unknown') ORDER BY count DESC, key"
    ).fetchall()
    return [{"key": r["key"], "count": int(r["count"])} for r in rows]


def _scalar(conn: _Conn, sql: str) -> int:
    return int(conn.execute(sql).fetchone()["n"])


def stats(days: int = 14) -> dict:
    with _connect() as conn:
        total = _scalar(conn, "SELECT COUNT(*) AS n FROM cases")
        not_found = _scalar(conn, "SELECT COUNT(*) AS n FROM cases WHERE not_found = 1")
        with_document = _scalar(conn, "SELECT COUNT(*) AS n FROM cases WHERE file_name IS NOT NULL")
        latencies = [
            r["latency_ms"]
            for r in conn.execute("SELECT latency_ms FROM cases WHERE latency_ms IS NOT NULL").fetchall()
        ]
        by_day_rows = conn.execute(
            "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS count "
            "FROM cases GROUP BY substr(created_at, 1, 10)"
        ).fetchall()
        result = {
            "total_cases": total,
            "not_found_rate": round(not_found / total, 3) if total else 0.0,
            "with_document": with_document,
            "latency_ms": {
                "avg": round(sum(latencies) / len(latencies)) if latencies else None,
                "p50": _percentile(latencies, 50),
                "p95": _percentile(latencies, 95),
            },
            "by_crisis_type": _counts(conn, "crisis_type"),
            "by_urgency": _counts(conn, "urgency"),
            "by_language": _counts(conn, "language"),
        }

    # Fill in zero-count days so the chart has a continuous axis.
    counts = {r["day"]: int(r["count"]) for r in by_day_rows}
    today = datetime.now(timezone.utc).date()
    result["per_day"] = [
        {"day": d.isoformat(), "count": counts.get(d.isoformat(), 0)}
        for d in (today - timedelta(days=i) for i in range(days - 1, -1, -1))
    ]
    return result
