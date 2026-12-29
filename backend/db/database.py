import logging
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from backend.config import APP_ENV, DATABASE_URL, DB_CONNECT_RETRIES, DB_CONNECT_RETRY_DELAY, DB_PATH

SQLITE_MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations" / "sqlite"
POSTGRES_MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations" / "postgres"

_log = logging.getLogger("taakeed_ops.db")


def translate_sqlite_to_postgres(sql: str) -> str:
    """Translates standard parameterized SQLite queries used across services to PostgreSQL syntax cleanly."""
    out = sql
    if re.search(r"INSERT\s+OR\s+IGNORE\s+INTO", out, re.I):
        out = re.sub(r"INSERT\s+OR\s+IGNORE\s+INTO", "INSERT INTO", out, flags=re.I)
        if "ON CONFLICT" not in out.upper():
            out = out.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
    if re.search(r"INSERT\s+OR\s+REPLACE\s+INTO\s+workspace_memberships", out, re.I):
        out = re.sub(r"INSERT\s+OR\s+REPLACE\s+INTO", "INSERT INTO", out, flags=re.I)
        out = out.rstrip().rstrip(";") + " ON CONFLICT (workspace_id, user_id) DO UPDATE SET role_id = EXCLUDED.role_id"
    out = re.sub(r":([a-zA-Z_][a-zA-Z0-9_]*)", r"%(\1)s", out)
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


def connect_with_retry(connect_fn: Callable[[], Any], max_retries: int = DB_CONNECT_RETRIES, base_delay: float = DB_CONNECT_RETRY_DELAY) -> Any:
    """Retries initial DB connection with capped backoff when Railway PostgreSQL is still starting up."""
    last_exc: Optional[Exception] = None
    attempts = max(1, int(max_retries))
    for attempt in range(1, attempts + 1):
        try:
            return connect_fn()
        except Exception as exc:
            last_exc = exc
            if attempt >= attempts:
                break
            delay = min(base_delay * attempt, 10.0)
            _log.warning("Database connection attempt %d/%d failed (%s); retrying in %.1fs", attempt, attempts, exc, delay)
            time.sleep(delay)
    raise RuntimeError(f"Failed to connect to database after {attempts} attempts: {last_exc}") from last_exc


class Database:
    """Dual-engine relational database layer:
    - Uses PostgreSQL 16 (psycopg v3) in Staging & Production (Railway DATABASE_URL).
    - NEVER silently falls back to SQLite in staging/production when DATABASE_URL is missing.
    - Uses SQLite WAL for local development and automated test suites.
    """
    def __init__(
        self,
        db_path: Optional[str] = None,
        database_url: Optional[str] = None,
        app_env: Optional[str] = None,
        connect_retries: int = DB_CONNECT_RETRIES,
        retry_delay: float = DB_CONNECT_RETRY_DELAY,
    ):
        env = (app_env or APP_ENV).strip().lower()
        url = database_url if database_url is not None else ("" if db_path else DATABASE_URL)
        self.is_postgres = url.startswith(("postgres://", "postgresql://"))

        if env in ("staging", "production") and not self.is_postgres:
            raise RuntimeError(
                f"PostgreSQL DATABASE_URL is required in {env} environment; silent fallback to SQLite is prohibited."
            )

        self.database_url = url.replace("postgres://", "postgresql://", 1) if url.startswith("postgres://") else url
        self.db_path = db_path or DB_PATH
        self.engine_name = "postgresql" if self.is_postgres else "sqlite"
        self.connect_retries = connect_retries
        self.retry_delay = retry_delay
        self._local = threading.local()
        self._init_lock = threading.Lock()
        self.migrate()

    def _open_postgres(self):
        import psycopg
        from psycopg.rows import dict_row
        raw = psycopg.connect(self.database_url, row_factory=dict_row, autocommit=False, connect_timeout=10)
        return _PostgresConnectionAdapter(raw)

    def connect(self):
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            return conn
        if self.is_postgres:
            conn = connect_with_retry(self._open_postgres, max_retries=self.connect_retries, base_delay=self.retry_delay)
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
            try:
                conn.close()
            except Exception:
                pass
            self._local.conn = None

    @contextmanager
    def transaction(self):
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                self.close()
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
        """Executes a live DB round-trip (SELECT 1 + migrations count) and recovers from stale connections once."""
        for attempt in range(2):
            try:
                conn = self.connect()
                ping = conn.execute("SELECT 1 AS ok").fetchone()
                if not ping or int(ping["ok"]) != 1:
                    raise RuntimeError("Database ping returned unexpected result")
                row = conn.execute("SELECT COUNT(*) AS c FROM schema_migrations").fetchone()
                return {
                    "connected": True,
                    "engine": self.engine_name,
                    "migrations_applied": int(row["c"]),
                }
            except Exception:
                self.close()
                if attempt == 1:
                    raise
        raise RuntimeError("Database health check failed")
