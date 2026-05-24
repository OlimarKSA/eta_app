"""
Mirrors the compiled LoginInfo.getRecordingDefs() and related helpers
from the legacy App_Code.dll.
"""

from db.connection import query


_REC_DEFS_SQL = """
SELECT
    t.RDRT_DEFINITION_NAME,
    t.RDRT_COMMENT,
    t.RDRT_USE_UTC,
    x.RDRX_ID,
    TO_CHAR(x.RDRX_OLDEST_TIME, 'MM/DD/YYYY HH24:MI:SS') AS RDRX_OLDEST_TIME,
    TO_CHAR(x.RDRX_LATEST_TIME, 'MM/DD/YYYY HH24:MI:SS') AS RDRX_LATEST_TIME,
    x.RDRX_CURRENT_STATE,
    UPPER(x.RDRX_DES_TABLE) AS RDRX_DES_TABLE,
    c.RDRCT_SYMBOL,
    d.RDRD_ORA_DATABASE
FROM RDR_TRANSFER x
JOIN RDR_TABLE      t ON t.RDRT_ID   = x.RDRX_RDRT_ID
JOIN RDR_DATABASES  d ON d.RDRD_ID   = x.RDRX_DES_DB
JOIN RDR_CONSTANT_TABLE c
     ON c.RDRCT_VALUE = x.RDRX_DES_DBTYPE
    AND c.RDRCT_COLUMN_NAME = 'RDRX_DES_DBTYPE'
WHERE x.RDRX_VISIBLE = 0
  AND (
        t.RDRT_RECORDING_MODE IN (0, 2)
     OR (t.RDRT_RECORDING_MODE IN (1, 3) AND t.RDRT_KEY_TABLE = 1)
  )
ORDER BY t.RDRT_DEFINITION_NAME
"""

_SAVED_QUERIES_SQL = """
SELECT RDRQ_NAME, RDRQ_SCOPE
FROM RDR_QUERY
WHERE (RDRQ_SCOPE = 2)
   OR (RDRQ_SCOPE = 0 AND UPPER(RDRQ_USER) = UPPER(:uname))
   OR (RDRQ_SCOPE = 1 AND RDRQ_PC = :pc)
ORDER BY RDRQ_NAME
"""

_TABLE_COLS_SQL = """
SELECT RDRC_RDBMS_COL_NAME
FROM RDR_COLUMNS
WHERE RDRC_TABLE_NAME = (
    SELECT RDRX_RDRT_ID FROM RDR_TRANSFER WHERE RDRX_ID = :xid
)
ORDER BY RDRC_UI_ORDER
"""

_VALIDATE_TABLE_SQL = """
SELECT 1
FROM RDR_TRANSFER x
JOIN RDR_TABLE t ON t.RDRT_ID = x.RDRX_RDRT_ID
WHERE UPPER(x.RDRX_DES_TABLE) = UPPER(:tname)
"""


def get_recording_defs(config_name: str) -> list[dict]:
    return query(config_name, _REC_DEFS_SQL)


def get_saved_queries(config_name: str, username: str, pc_name: str) -> list[dict]:
    return query(config_name, _SAVED_QUERIES_SQL, {"uname": username, "pc": pc_name})


def get_table_columns(config_name: str, transfer_id: int) -> list[str]:
    rows = query(config_name, _TABLE_COLS_SQL, {"xid": transfer_id})
    return [r["rdrc_rdbms_col_name"] for r in rows]


def is_registered_table(config_name: str, table_name: str) -> bool:
    """Return True only if *table_name* exists in RDR_TRANSFER (whitelist check)."""
    return bool(query(config_name, _VALIDATE_TABLE_SQL, {"tname": table_name}))
