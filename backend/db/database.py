import re
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Optional

from backend.config import DATABASE_URL, DB_PATH

SQLITE_MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations" / "sqlite"
POSTGRES_MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations" / "postgres"


def translate_sqlite_to_postgres(sql: str) -> str:
    """Translates standard parameterized SQLite queries used across services to PostgreSQL syntax cleanly."""
    out = sql
    # 1. INSERT OR IGNORE INTO ... -> INSERT INTO ... ON CONFLICT DO NOTHING
    if re.search(r"INSERT\s+OR\s+IGNORE\s+INTO", out, re.I):
        out = re.sub(r"INSERT\s+OR\s+IGNORE\s+INTO", "INSERT INTO", out, flags=re.I)
        if "ON CONFLICT" not in out.upper():
            out = out.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
    # 2. INSERT OR REPLACE INTO workspace_memberships(...) -> ON CONFLICT (workspace_id, user_id) DO UPDATE
    if re.search(r"INSERT\s+OR\s+REPLACE\s+INTO\s+workspace_memberships", out, re.I):
        out = re.sub(r"INSERT\s+OR\s+REPLACE\s+INTO", "INSERT INTO", out, flags=re.I)
        out = out.rstrip().rstrip(";") + " ON CONFLICT (workspace_id, user_id) DO UPDATE SET role_id = EXCLUDED.role_id"
    # 3. Named parameters :name -> %(name)s
    out = re.sub(r":([a-zA-Z_][a-zA-Z0-9_]*)", r"%(\1)s", out)
    # 4. Positional ? -> %s (outside single quotes)
    parts = out.split("'")
    for i in range(0, len(parts), 2):
        parts[i] = parts[i].replace("?", "%s")
    return "'".join(parts)


class _PostgresConnectionAdapter:
    """Thin adapter giving psycopg v3 connections the exact .execute() / .executemany() / .commit() API used by services."""
    def __init__(self, raw_conn):
        self._conn = raw_conn

    def execute(self, sql: str, params: Any = None):
        pg_sql = translate_sqlite_to_postgres(sql)
        cur = self._conn.cursor()
        cur.execute(pg_sql, params if params is not None else ())
        return cur

    def executemany(self, sql: str, seq_of_params: Iterable[Any]):
        pg_sql = translate_sqlite_to_postgres(sql)
        cur = self._conn.cursor()
        cur.executemany(pg_sql, seq_of_params)
        return cur

    def executescript(self, script_sql: str):
        cur = self._conn.cursor()
        cur.execute(script_sql)
        return cur

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()


class Database:
    """Dual-engine relational database layer:
    - Uses PostgreSQL 16 (psycopg v3) automatically when DATABASE_URL starts with postgres:// or postgresql:// (Render Staging & Production).
    - Uses SQLite WAL when running locally or in automated test suites with an explicit db_path.
    """
    def __init__(self, db_path: Optional[str] = None, database_url: Optional[str] = None):
        url = database_url if database_url is not None else ("" if db_path else DATABASE_URL)
        self.is_postgres = url.startswith(("postgres://", "postgresql://"))
        self.database_url = url.replace("postgres://", "postgresql://", 1) if url.startswith("postgres://") else url
        self.db_path = db_path or DB_PATH
        self.engine_name = "postgresql" if self.is_postgres else "sqlite"
        self._local = threading.local()
        self._init_lock = threading.Lock()
        self.migrate()

    def connect(self):
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            return conn
        if self.is_postgres:
            import psycopg
            from psycopg.rows import dict_row
            raw = psycopg.connect(self.database_url, row_factory=dict_row, autocommit=False)
            conn = _PostgresConnectionAdapter(raw)
        else:
            conn = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute("PRAGMA cache_size = -16000;")
        self._local.conn = conn
        return conn

    def close(self):
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    @contextmanager
    def transaction(self):
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def migrate(self):
        with self._init_lock:
            conn = self.connect()
            mig_dir = POSTGRES_MIGRATIONS_DIR if self.is_postgres else SQLITE_MIGRATIONS_DIR
            for sf in sorted(mig_dir.glob("*.sql")):
                version = sf.stem
                try:
                    if conn.execute("SELECT 1 FROM schema_migrations WHERE version = ?", (version,)).fetchone():
                        continue
                except Exception:
                    conn.rollback()
                conn.executescript(sf.read_text(encoding="utf-8"))
                conn.commit()

    def health_check(self) -> dict:
        conn = self.connect()
        row = conn.execute("SELECT COUNT(*) AS c FROM schema_migrations").fetchone()
        return {"engine": self.engine_name, "migrations_applied": int(row["c"])}
