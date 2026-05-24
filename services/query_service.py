"""
Replicates the compiled eterraarchive.jsp.Query class behaviour:
fetching time-range data from arbitrary registered Oracle tables,
returning tabular rows or a streaming CSV export.
"""

import csv
import io
import logging
from datetime import datetime, timedelta

from flask import Response

from config import Config
from db.connection import query as db_query
from services.recording_service import is_registered_table
from utils.sanitize import validate_identifier

logger = logging.getLogger(__name__)

_TS_FMT  = "MM/DD/YYYY HH24:MI:SS"       # Oracle format mask
_PY_FMT  = "%m/%d/%Y %H:%M:%S"           # Python equivalent


def _resolve_times(params: dict) -> tuple[str, str]:
    if params.get("time_mode") == "absolute":
        return params["start_time"], params["end_time"]
    hours = int(params.get("offset_hours", 1))
    end   = datetime.now()
    start = end - timedelta(hours=hours)
    return start.strftime(_PY_FMT), end.strftime(_PY_FMT)


def fetch_tabular(
    config_name: str,
    table_name: str,
    params: dict,
) -> list[dict]:
    """
    Return rows from *table_name* for the requested time window.
    The table name is validated against RDR_TRANSFER before use.
    """
    if not is_registered_table(config_name, table_name):
        raise ValueError(f"Table '{table_name}' is not a registered recording table.")

    safe_table = validate_identifier(table_name)
    start, end = _resolve_times(params)

    sql = f"""
    SELECT *
    FROM {safe_table}
    WHERE HIST_TIMESTAMP >= TO_DATE(:start_time, '{_TS_FMT}')
      AND HIST_TIMESTAMP <= TO_DATE(:end_time,   '{_TS_FMT}')
    ORDER BY HIST_TIMESTAMP
    FETCH FIRST :max_rows ROWS ONLY
    """
    return db_query(
        config_name,
        sql,
        {"start_time": start, "end_time": end, "max_rows": Config.MAX_RECS},
        timeout_s=Config.SQL_TIMEOUT,
    )


def export_csv(config_name: str, table_name: str, params: dict) -> Response:
    rows = fetch_tabular(config_name, table_name, params)
    output = io.StringIO()
    if rows:
        writer = csv.DictWriter(output, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{table_name}.csv"',
            "Cache-Control": "no-store",
        },
    )
