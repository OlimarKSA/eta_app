"""
Oracle connection pool manager.

Pools are keyed by the database config name (Production / Replica / Ipad).
All public functions accept that name and route to the correct pool.
"""

import logging
import os
from contextlib import contextmanager
from typing import Any

import oracledb

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Thick mode — required for Oracle 11g servers (thin mode needs 12.1+).
# Set ORACLE_CLIENT_DIR in .env to the Instant Client folder.
# ---------------------------------------------------------------------------
_client_dir = os.environ.get("ORACLE_CLIENT_DIR", "").strip()
if _client_dir:
    try:
        oracledb.init_oracle_client(lib_dir=_client_dir)
        logger.info("oracledb thick mode enabled: %s", _client_dir)
    except Exception as e:
        logger.warning("Could not enable thick mode (%s): %s", _client_dir, e)
else:
    logger.warning(
        "ORACLE_CLIENT_DIR not set — using thin mode. "
        "Set ORACLE_CLIENT_DIR in .env if the server is Oracle 11g."
    )

_pools: dict[str, oracledb.ConnectionPool] = {}


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------

def init_pools(config: dict) -> None:
    """Create one connection pool per configured database.  Call once at startup."""
    for name, cfg in config["DB_CONFIGS"].items():
        if not cfg.get("password"):
            logger.warning("DB_CONFIGS['%s'] has no password — pool skipped", name)
            continue
        try:
            pool = oracledb.create_pool(
                user=cfg["user"],
                password=cfg["password"],
                dsn=cfg["dsn"],
                min=config["POOL_MIN"],
                max=config["POOL_MAX"],
                increment=config["POOL_INCREMENT"],
            )
            _pools[name] = pool
            logger.info("Connection pool ready: %s (%s)", name, cfg["dsn"])
        except Exception:
            logger.exception("Failed to create pool for %s", name)


def close_pools() -> None:
    for name, pool in list(_pools.items()):
        try:
            pool.close()
            logger.info("Pool closed: %s", name)
        except Exception:
            logger.warning("Error closing pool %s", name, exc_info=True)
    _pools.clear()


# ---------------------------------------------------------------------------
# Connection helpers
# ---------------------------------------------------------------------------

@contextmanager
def get_connection(config_name: str):
    pool = _pools.get(config_name)
    if pool is None:
        raise RuntimeError(
            f"No active connection pool for '{config_name}'. "
            "Check DB_* environment variables and server startup logs."
        )
    conn = pool.acquire()
    try:
        yield conn
    finally:
        pool.release(conn)


# ---------------------------------------------------------------------------
# Public query helpers  (always use parameterized :name binds)
# ---------------------------------------------------------------------------

def query(
    config_name: str,
    sql: str,
    params: dict[str, Any] | None = None,
    timeout_s: int = 600,
) -> list[dict]:
    """Execute SELECT, return list of lowercase-keyed dicts."""
    with get_connection(config_name) as conn:
        with conn.cursor() as cur:
            cur.callTimeout = timeout_s * 1000
            cur.execute(sql, params or {})
            if cur.description is None:
                return []
            cols = [d[0].lower() for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]


def execute(
    config_name: str,
    sql: str,
    params: dict[str, Any] | None = None,
    timeout_s: int = 60,
) -> int:
    """Execute INSERT / UPDATE / DELETE, commit, return rowcount."""
    with get_connection(config_name) as conn:
        with conn.cursor() as cur:
            cur.callTimeout = timeout_s * 1000
            cur.execute(sql, params or {})
            conn.commit()
            return cur.rowcount


def authenticate(dsn: str, username: str, password: str) -> tuple[bool, str]:
    """
    Attempt a direct login to verify credentials without touching the pool.

    Returns (True, "ok") on success.
    Returns (False, "invalid_credentials") for ORA-01017 (wrong user/password).
    Returns (False, "db_unavailable") for any other error (network, listener, etc.).
    """
    try:
        conn = oracledb.connect(user=username, password=password, dsn=dsn)
        conn.close()
        logger.info("authenticate OK  user=%s dsn=%s", username, dsn)
        return True, "ok"
    except oracledb.DatabaseError as e:
        code = e.args[0].code if e.args else 0
        if code == 1017:
            logger.warning("authenticate FAIL (bad credentials) user=%s dsn=%s", username, dsn)
            return False, "invalid_credentials"
        logger.warning("authenticate FAIL (db error %s) user=%s dsn=%s error=%s", code, username, dsn, e)
        return False, "db_unavailable"
