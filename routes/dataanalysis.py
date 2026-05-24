"""
All /dataanalysis/* routes.

Each route mirrors one (or more) legacy ASPX pages, using the same Oracle
queries but with parameterised binds instead of string concatenation.
"""

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import wraps

import oracledb
from flask import (
    Blueprint, jsonify, redirect, render_template,
    request, session, url_for,
)

from db.connection import execute as db_execute, get_connection, query as db_query
from services.recording_service import get_recording_defs, get_saved_queries
from services.query_service import export_csv, fetch_tabular
from utils.sanitize import validate_in_flag, validate_like

da_bp  = Blueprint("dataanalysis", __name__)
logger = logging.getLogger(__name__)

_TS_FMT = "MM/DD/YYYY HH24:MI:SS"


# ---------------------------------------------------------------------------
# Auth guard
# ---------------------------------------------------------------------------

def login_required(f):
    @wraps(f)
    def _wrapper(*args, **kwargs):
        if "config_name" not in session:
            return redirect(url_for("auth.login"))
        return f(*args, **kwargs)
    return _wrapper


def _db() -> str:
    return session["config_name"]


# ---------------------------------------------------------------------------
# Landing page  (mirrors default.aspx)
# ---------------------------------------------------------------------------

@da_bp.route("/")
@login_required
def default():
    config_name = _db()
    rec_defs = get_recording_defs(config_name)
    saved_queries = get_saved_queries(
        config_name,
        session.get("username", ""),
        request.remote_addr,
    )
    show_custom = (config_name == "Production")
    return render_template(
        "dataanalysis/default.html",
        rec_defs=rec_defs,
        saved_queries=saved_queries,
        config_name=config_name,
        show_custom=show_custom,
    )


# ---------------------------------------------------------------------------
# Historical query pipeline  (mirrors histquery → histquerysubmit → histresults)
# ---------------------------------------------------------------------------

@da_bp.route("/histquery")
@login_required
def histquery():
    return render_template(
        "dataanalysis/histquery.html",
        table_id=request.args.get("table", ""),
        table_name=request.args.get("id", ""),
        qtype=request.args.get("qtype", "init"),
    )


@da_bp.route("/histresults")
@login_required
def histresults():
    table_name = request.args.get("table", "")
    start_time = request.args.get("start_time", "")
    end_time   = request.args.get("end_time",   "")
    fmt        = request.args.get("format", "tabular")

    q_params = {"time_mode": "absolute", "start_time": start_time, "end_time": end_time}

    if fmt == "export":
        return export_csv(_db(), table_name, q_params)

    try:
        rows    = fetch_tabular(_db(), table_name, q_params)
        columns = list(rows[0].keys()) if rows else []
        error   = None
    except Exception as exc:
        logger.exception("histresults error table=%s", table_name)
        rows, columns, error = [], [], str(exc)

    return render_template(
        "dataanalysis/histtabular.html",
        rows=rows,
        columns=columns,
        table_name=table_name,
        start_time=start_time,
        end_time=end_time,
        fmt=fmt,
        error=error,
    )


# ---------------------------------------------------------------------------
# MW Drops monitor  (mirrors drops.aspx — auto-refresh every 10 s)
# ---------------------------------------------------------------------------

@da_bp.route("/drops")
@login_required
def drops():
    drops_rows = db_query(_db(), f"""
        SELECT
            TO_CHAR(TM, '{_TS_FMT}') AS tm,
            SUBSTN, DEVTYP, DEVICE, ID, PREV, CURV, PERCENT,
            CASE
                WHEN PREV > 0 THEN
                    CASE WHEN PERCENT > 0
                        THEN 'Drop= '    || ABS(PREV-CURV) || ' -> ' || ABS(PERCENT) || '%'
                        ELSE 'Gen inc. ' || ABS(PREV-CURV) || ' = '  || ABS(PERCENT) || '%'
                    END
                ELSE
                    CASE WHEN PERCENT > 0
                        THEN 'Load inc. by ' || ABS(PREV-CURV) || ' = '  || ABS(PERCENT) || '%'
                        ELSE 'Load decr. '   || ABS(PREV-CURV) || ' = '  || ABS(PERCENT) || '%'
                    END
            END AS msg
        FROM eta_user.anl_2s_drops
        ORDER BY 1 DESC, SUBSTN, DEVTYP, DEVICE
    """)

    incident_rows = db_query(_db(), f"""
        SELECT
            TO_CHAR(TM, '{_TS_FMT}') AS tm,
            SUBSTN, DEVTYP, DEVICE, ID, PREV, CURV,
            (PREV - CURV) AS drop_mw
        FROM eta_user.incident
        WHERE TM > SYSDATE - 3
          AND CURV >= 0
          AND (PREV - CURV) > 0
          AND DEVICE NOT IN ('2GT14')
        ORDER BY 1 DESC, SUBSTN, DEVTYP, DEVICE
    """)

    return render_template(
        "dataanalysis/drops.html",
        drops_rows=drops_rows,
        incident_rows=incident_rows,
    )


# ---------------------------------------------------------------------------
# Incident detail  (mirrors dropsdetail.aspx)
# ---------------------------------------------------------------------------

@da_bp.route("/dropsdetail")
@login_required
def dropsdetail():
    # Legacy URL encoding: space → hyphen.  Restore for Oracle date parsing.
    inc_time = request.args.get("time", "").replace("-", " ")

    def _inc(offset: int) -> list[dict]:
        return db_query(_db(), """
            SELECT * FROM TABLE(ETA_USER.INC_PKG.INC_FUNC(:t, :o))
            ORDER BY dname
        """, {"t": inc_time, "o": offset})

    def _inter(offset: int) -> list[dict]:
        return db_query(_db(), """
            SELECT TRUNC(VALUE, 2) AS value
            FROM TABLE(ETA_USER.INC_PKG.INTER_FUNC(:t, :o))
        """, {"t": inc_time, "o": offset})

    def _anl(substn, id_, device, devtyp=None, schema="eta_user.") -> list[dict]:
        devtyp_clause = "AND DEVTYP = :devtyp" if devtyp else ""
        extra = {"devtyp": devtyp} if devtyp else {}
        return db_query(_db(), f"""
            SELECT
                TO_CHAR(HIST_TIMESTAMP, '{_TS_FMT}') AS ts,
                TRUNC(VALUE, 2)                       AS value
            FROM {schema}ANL_2S d, {schema}ANL_2S_key k
            WHERE d.table_index = k.table_index
              AND SUBSTN        = :substn
              AND ID            = :id
              AND DEVICE        = :device
              {devtyp_clause}
              AND his_active_key = 1
              AND HIST_TIMESTAMP >= TO_DATE(:t, '{_TS_FMT}') - (1/24/60)*3
              AND HIST_TIMESTAMP <  TO_DATE(:t, '{_TS_FMT}') + (1/24/60)*3
        """, {"substn": substn, "id": id_, "device": device, "t": inc_time, **extra})

    return render_template(
        "dataanalysis/dropsdetail.html",
        inc_time   = inc_time,
        at_time    = _inc(0),
        after_1m   = _inc(-1),
        before_1m  = _inc(3),
        inter_after  = _inter(-1),
        inter_before = _inter(3),
        # Chart datasets
        freq_data  = _anl("SCADA-D",  "SHZ",    "GPSENCC"),
        inter_soa  = _anl("SRCC",     "NINT",   "SRCC"),
        inter_coa  = _anl("CALC",     "MW",     "G1_WEST"),
        inter_eoa  = _anl("MAPPED",   "ICHG",   "MAPPED"),
        inter_gcc  = _anl("SYS_CALC", "MW",     "GCCIA_ICHG"),
        demand_d   = _anl("ANL_2S",   "MW",     "KSADEMAN2", devtyp="VL"),
        demand_o   = _anl("ANL_2S",   "MW",     "KSAONLIN",  devtyp="VL"),
        gen_woa    = _anl("ANL_2S",   "GEN",    "WOA_GEN",   devtyp="ND"),
        gen_soa    = _anl("ANL_2S",   "RTMW",   "TOT_GEN",   devtyp="VL"),
        gen_coa    = _anl("ANL_2S",   "MW",     "GENTOT",    devtyp="VL"),
        gen_eoa    = _anl("ANL_2S",   "MW",     "TOTAL_SYSTEM", devtyp="GEN"),
    )


# ---------------------------------------------------------------------------
# Data Quality  (mirrors quality.aspx)
# ---------------------------------------------------------------------------

@da_bp.route("/quality")
@login_required
def quality():
    substn = validate_like(request.args.get("substn", "%"))

    substations = db_query(_db(), "SELECT DISTINCT SUBSTATION FROM eta_user.qual ORDER BY 1")

    summary_rows = db_query(_db(), """
        SELECT
            SUM(GOOD + BAD)   AS cnt,
            SUM(GOOD)         AS good,
            SUM(BAD)          AS bad,
            SUM(SUSPECT)      AS suspect,
            SUM(REPLACED)     AS replaced,
            TRUNC(
                SUM((GOOD + BAD) * PERCENT / 100) / NULLIF(SUM(GOOD + BAD), 0),
            2) * 100           AS pp
        FROM eta_user.QUAL
        WHERE SUBSTATION LIKE :substn
    """, {"substn": substn})

    detail = db_query(_db(), """
        SELECT
            ROWNUM             AS rn,
            SUBSTATION,
            (GOOD + BAD)       AS cnt,
            GOOD, BAD, SUSPECT, REPLACED, PERCENT
        FROM eta_user.QUAL
        WHERE SUBSTATION LIKE :substn
        ORDER BY PERCENT
    """, {"substn": substn})

    return render_template(
        "dataanalysis/quality.html",
        substations=substations,
        summary=summary_rows[0] if summary_rows else None,
        detail=detail,
        selected_substn=substn,
    )


# ---------------------------------------------------------------------------
# Units Standby  (mirrors units_eta.aspx)
# ---------------------------------------------------------------------------

@da_bp.route("/units")
@login_required
def units():
    region = validate_like(request.args.get("region", "%"))
    substn = validate_like(request.args.get("substn", "%"))
    onln   = validate_in_flag(request.args.get("onln", "0,1"))
    stby   = validate_in_flag(request.args.get("stby",  "0,1"))

    standby_summary = db_query(_db(), f"""
        SELECT
            DECODE(SUBSTN,
                'NCC_CALC', 1,
                DECODE(SUBSTN, 'SYS_CALC', 3,
                    DECODE(SUBSTN, 'COA', 2, 4))) AS ord,
            DECODE(SUBSTN,
                'NCC_CALC',  'KSA',
                DECODE(SUBSTN, 'SYS_CALC', 'ERCC',
                    DECODE(SUBSTN, 'COA', 'CRCC', SUBSTN))) AS region,
            TRUNC(VALUE, 2) AS stb
        FROM eta_user.UNITS_STBY_ANA
        WHERE (DEVTYP = 'VL'     AND DEVICE = 'KSASTDBY')
           OR (DEVTYP = 'VL'     AND DEVICE = 'STANDBY_GEN')
           OR (DEVTYP = 'ND'     AND DEVICE = 'TOTAL_SB')
           OR (SUBSTN = 'COA'    AND DEVTYP = 'GENERI' AND ID = 'STBY')
           OR (DEVICE = 'SYSTEM_STDBY' AND ID = 'MW')
        ORDER BY 1
    """)

    hot_cold = db_query(_db(), """
        SELECT
            REGION,
            DECODE(hot,  NULL, 0, hot)  AS hot,
            DECODE(cold, NULL, 0, cold) AS cold
        FROM eta_user.units_view
        WHERE REGION <> 'NotSec'
    """)

    # onln and stby are validated to safe literals — safe to embed
    regions = db_query(_db(), f"""
        SELECT DISTINCT REGION AS dist
        FROM eta_user.units_stby
        WHERE REGION  <> 'NotSec'
          AND SUBSTN  LIKE :substn
          AND ONLN    IN ({onln})
          AND STANDBY IN ({stby})
        ORDER BY 1
    """, {"substn": substn})

    substns = db_query(_db(), f"""
        SELECT DISTINCT SUBSTN AS dist
        FROM eta_user.units_stby
        WHERE REGION  <> 'NotSec'
          AND REGION  LIKE :region
          AND ONLN    IN ({onln})
          AND STANDBY IN ({stby})
        ORDER BY 1
    """, {"region": region})

    unit_rows = db_query(_db(), f"""
        SELECT
            u.REGION, u.SUBSTN, u.DEVTYP, u.DEVICE,
            DECODE(u.QUALITY,    1, '',  '?') AS quality,
            DECODE(u.ONLN,       1,  1,   0)  AS onln,
            DECODE(u.STANDBY,    1,  1,   0)  AS standby,
            DECODE(c.CAPMX,   NULL,  0, c.CAPMX)       AS capacity,
            DECODE(u.GENERATION, NULL, 0, u.GENERATION) AS generation,
            DECODE(u.HOTRESERV,  1,  1,   0)  AS hotreserv,
            DECODE(u.COLDRESERV, 1,  1,   0)  AS coldreserv
        FROM eta_user.units_stby u
        JOIN eta_user.units_capmx c
          ON u.SUBSTN = c.PL AND u.DEVICE = c.ID
        WHERE u.REGION  <> 'NotSec'
          AND u.REGION  LIKE :region
          AND u.SUBSTN  LIKE :substn
          AND u.ONLN    IN ({onln})
          AND u.STANDBY IN ({stby})
        ORDER BY u.REGION, u.SUBSTN, u.DEVTYP, u.DEVICE
    """, {"region": region, "substn": substn})

    return render_template(
        "dataanalysis/units.html",
        standby_summary=standby_summary,
        hot_cold=hot_cold,
        regions=regions,
        substns=substns,
        unit_rows=unit_rows,
        selected_region=region,
        selected_substn=substn,
        selected_onln=onln,
        selected_stby=stby,
    )


@da_bp.route("/units/update", methods=["POST"])
@login_required
def units_update():
    """
    Update hot/cold reserve flags for one unit.
    Replaces the legacy URL-parameter UPDATE that was vulnerable to injection.
    All four identifying columns are bound as parameters.
    """
    action = request.form.get("action")   # "hot" or "cold"
    val    = request.form.get("val", "0")
    region = request.form.get("region", "")
    substn = request.form.get("substn", "")
    devtyp = request.form.get("devtyp", "")
    device = request.form.get("device", "")

    if action not in ("hot", "cold") or val not in ("0", "1"):
        return jsonify({"error": "Invalid request"}), 400

    col_set = "hotreserv"  if action == "hot"  else "coldreserv"
    col_clr = "coldreserv" if action == "hot"  else "hotreserv"

    where  = "REGION = :region AND SUBSTN = :substn AND DEVTYP = :devtyp AND DEVICE = :device"
    p_base = {"val": int(val), "region": region, "substn": substn, "devtyp": devtyp, "device": device}

    for tbl in ("eta_user.units_stby_ana", "eta_user.units_stby_pnt"):
        db_execute(_db(), f"UPDATE {tbl} SET {col_set} = :val WHERE {where}", p_base)
        if val == "1":
            p_clr = {**p_base, "zero": 0}
            db_execute(_db(), f"UPDATE {tbl} SET {col_clr} = :zero WHERE {where}", p_clr)

    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# Load Forecast  (mirrors lf.aspx)
# ---------------------------------------------------------------------------

@da_bp.route("/lf")
@login_required
def lf():
    rows = db_query(_db(), f"""
        SELECT
            TO_CHAR(F.EXECUTIONTIME,  '{_TS_FMT}') AS executiontime,
            TO_CHAR(F.HIST_TIMESTAMP, '{_TS_FMT}') AS hist_timestamp,
            NCC_LOAD, NCC_FORECAST,
            COA_LOAD, COA_FORECAST,
            EOA_LOAD, EOA_FORECAST,
            SOA_LOAD, SOA_FORECAST,
            WOA_LOAD, WOA_FORECAST
        FROM (
            SELECT EXECUTIONTIME, ID, HIST_TIMESTAMP, ROUND(VALUE, 2) AS load_val
            FROM lf
            WHERE vtype = 'LOAD'
              AND ID NOT LIKE '%_EXT'
              AND EXECUTIONTIME = (SELECT MAX(EXECUTIONTIME) FROM lf)
        ) PIVOT (SUM(load_val) AS LOAD FOR ID IN (
            'NCC' AS NCC, 'COA' AS COA, 'EOA' AS EOA, 'SOA' AS SOA, 'WOA' AS WOA
        )) L
        RIGHT OUTER JOIN (
            SELECT EXECUTIONTIME, ID, HIST_TIMESTAMP, ROUND(VALUE, 2) AS forecast_val
            FROM lf
            WHERE vtype = 'FORECAST'
              AND ID NOT LIKE '%_EXT'
              AND EXECUTIONTIME = (SELECT MAX(EXECUTIONTIME) FROM lf)
        ) PIVOT (SUM(forecast_val) AS FORECAST FOR ID IN (
            'NCC' AS NCC, 'COA' AS COA, 'EOA' AS EOA, 'SOA' AS SOA, 'WOA' AS WOA
        )) F ON L.HIST_TIMESTAMP = F.HIST_TIMESTAMP
        ORDER BY F.EXECUTIONTIME DESC, F.HIST_TIMESTAMP
    """)
    exec_time = rows[0]["executiontime"] if rows else ""
    return render_template("dataanalysis/lf.html", rows=rows, exec_time=exec_time)


# ---------------------------------------------------------------------------
# OPA Loads  (mirrors opa.aspx)
# ---------------------------------------------------------------------------

@da_bp.route("/opa")
@login_required
def opa():
    rows = db_query(_db(), f"""
        SELECT
            TO_CHAR(HIST_TIMESTAMP, '{_TS_FMT}') AS hist_timestamp,
            ROUND(MAX(SOA), 2) AS opa_soa,
            ROUND(MAX(WOA), 2) AS opa_woa,
            ROUND(MAX(COA), 2) AS opa_coa,
            ROUND(MAX(EOA), 2) AS opa_eoa
        FROM (
            SELECT * FROM load
            WHERE hist_timestamp > SYSDATE - 1
              AND area IN ('SRCC', 'WRCC', 'RYAD', 'EOA')
        ) d
        PIVOT (SUM(load) FOR area IN (
            'SRCC' AS SOA, 'WRCC' AS WOA, 'RYAD' AS COA, 'EOA' AS EOA
        )) p
        GROUP BY hist_timestamp
        ORDER BY hist_timestamp
    """)
    return render_template("dataanalysis/opa.html", rows=rows)


# ---------------------------------------------------------------------------
# Voltage Level  (mirrors VoltageLevel.aspx)
# ---------------------------------------------------------------------------

@da_bp.route("/voltage-level")
@login_required
def voltage_level():
    region = validate_like(request.args.get("region", "%"))
    kv     = validate_like(request.args.get("kv", "%"))

    regions = db_query(_db(), """
        SELECT DISTINCT region AS dist
        FROM eta_user.kv_view
        WHERE kv LIKE :kv
        ORDER BY 1
    """, {"kv": kv})

    kvs = db_query(_db(), """
        SELECT DISTINCT kv AS dist
        FROM eta_user.kv_view
        WHERE region LIKE :region
        ORDER BY 1 DESC
    """, {"region": region})

    rows = db_query(_db(), """
        SELECT region, SUBSTN, KV
        FROM eta_user.kv_view
        WHERE region LIKE :region
          AND kv     LIKE :kv
        ORDER BY region ASC, KV DESC, SUBSTN ASC
    """, {"region": region, "kv": kv})

    return render_template(
        "dataanalysis/voltage_level.html",
        regions=regions,
        kvs=kvs,
        rows=rows,
        selected_region=region,
        selected_kv=kv,
        row_count=len(rows),
    )


# ---------------------------------------------------------------------------
# Dashboard  (Historical Recording Data Monitoring)
# ---------------------------------------------------------------------------

_DASHBOARD_SQL = """
SELECT t.rdrt_definition_name        AS NAME,
       t.rdrt_comment                AS DESCRIPTION,
       x.rdrx_oldest_time            AS FROM_TIME,
       x.rdrx_latest_time            AS TO_TIME,
       c.rdrct_symbol                AS DATA_LOCATION,
       UPPER(x.rdrx_des_table)       AS TABLE_NAME,
       d.rdrd_ora_database           AS DATABASE_NAME
FROM   rdr_transfer       x
JOIN   rdr_table          t ON t.rdrt_id          = x.rdrx_rdrt_id
JOIN   rdr_databases      d ON x.rdrx_des_db      = d.rdrd_id
JOIN   rdr_constant_table c ON c.rdrct_value       = x.rdrx_des_dbtype
                            AND c.rdrct_column_name = 'RDRX_DES_DBTYPE'
WHERE  x.rdrx_visible = 0
  AND  x.rdrx_latest_time  >= ADD_MONTHS(SYSDATE, -1)
ORDER BY t.rdrt_definition_name
"""


@da_bp.route("/dashboard")
@login_required
def dashboard():
    return render_template("dataanalysis/dashboard.html")


@da_bp.route("/dashboard/data")
@login_required
def dashboard_data():
    config_name = _db()
    try:
        rows = db_query(config_name, _DASHBOARD_SQL)
        # Flask 3 / werkzeug serialises naive datetimes with http_date(), which
        # mislabels the raw Oracle wall-clock value (UTC+3) as "GMT".
        # Convert to ISO strings here so the JS fmtDate() receives a clean
        # "YYYY-MM-DDTHH:MM:SS" value and can display it as-is (UTC+3).
        from datetime import datetime as _dt
        for row in rows:
            for k, v in row.items():
                if isinstance(v, _dt):
                    row[k] = v.strftime('%Y-%m-%dT%H:%M:%S')
        return jsonify({"success": True, "data": rows, "count": len(rows)})
    except oracledb.DatabaseError as e:
        logger.warning("dashboard query error: %s", e)
        return jsonify({"success": False, "error": str(e)}), 500


# ---------------------------------------------------------------------------
# Governor Response  (mirrors GovernerResponseNew.aspx)
# ---------------------------------------------------------------------------

_GR_ORA_FMT = "MM/DD/YYYY HH24:MI:SS"
_GR_PY_ORA  = "%m/%d/%Y %H:%M:%S"
_GR_PY_DL   = "%Y-%m-%dT%H:%M"


def _gr_parse(param: str, default: datetime) -> datetime:
    """Parse datetime-local or Oracle-format date from query string."""
    raw = request.args.get(param, "").strip()
    if raw:
        for fmt in (_GR_PY_DL, _GR_PY_ORA):
            try:
                return datetime.strptime(raw, fmt)
            except ValueError:
                continue
    return default


def _gr_query(config_name: str, sql: str, params: dict) -> list:
    return db_query(config_name, sql, params)


@da_bp.route("/governorresponse")
@login_required
def governorresponse():
    config_name = _db()
    now = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=3)

    region = validate_like(request.args.get("region", "%"))
    substn = validate_like(request.args.get("substn", "%"))
    devtyp = validate_like(request.args.get("devtyp", "%"))
    device = validate_like(request.args.get("device", "%"))

    dt_dbefore = _gr_parse("dbefore", now - timedelta(hours=1))
    dt_dafter  = _gr_parse("dafter",  now)
    dt_resp1   = _gr_parse("resp1",   now - timedelta(minutes=45))
    dt_resp2   = _gr_parse("resp2",   now - timedelta(minutes=30))
    dt_resp3   = _gr_parse("resp3",   now - timedelta(minutes=15))

    dbefore = dt_dbefore.strftime(_GR_PY_ORA)
    dafter  = dt_dafter.strftime(_GR_PY_ORA)
    resp1   = dt_resp1.strftime(_GR_PY_ORA)
    resp2   = dt_resp2.strftime(_GR_PY_ORA)
    resp3   = dt_resp3.strftime(_GR_PY_ORA)

    dl_dbefore = dt_dbefore.strftime(_GR_PY_DL)
    dl_dafter  = dt_dafter.strftime(_GR_PY_DL)
    dl_resp1   = dt_resp1.strftime(_GR_PY_DL)
    dl_resp2   = dt_resp2.strftime(_GR_PY_DL)
    dl_resp3   = dt_resp3.strftime(_GR_PY_DL)

    freq_data = _gr_query(config_name, f"""
        SELECT TO_CHAR(d.HIST_TIMESTAMP, '{_GR_ORA_FMT}') AS ts,
               TRUNC(d.VALUE, 2) AS value
        FROM eta_user.ANL_2S d
        JOIN eta_user.ANL_2S_KEY k ON d.TABLE_INDEX = k.TABLE_INDEX
        WHERE k.SUBSTN        = 'SCADA-D'
          AND k.ID             = 'SHZ'
          AND k.DEVICE         = 'GPSENCC'
          AND k.HIS_ACTIVE_KEY = 1
          AND d.HIST_TIMESTAMP >= TO_DATE(:dbefore, '{_GR_ORA_FMT}')
          AND d.HIST_TIMESTAMP <  TO_DATE(:dafter,  '{_GR_ORA_FMT}')
        ORDER BY d.HIST_TIMESTAMP
    """, {"dbefore": dbefore, "dafter": dafter})

    regions = _gr_query(config_name, """
        SELECT DISTINCT REGION AS dist
        FROM eta_user.UNITS_STBY
        WHERE REGION <> 'NotSec'
          AND SUBSTN LIKE :substn
        ORDER BY 1
    """, {"substn": substn})

    substns = _gr_query(config_name, """
        SELECT DISTINCT SUBSTN AS dist
        FROM eta_user.UNITS_STBY
        WHERE REGION <> 'NotSec'
          AND REGION LIKE :region
        ORDER BY 1
    """, {"region": region})

    devtyps = _gr_query(config_name, """
        SELECT DISTINCT DEVTYP AS dist
        FROM eta_user.UNITS_STBY
        WHERE REGION <> 'NotSec'
          AND REGION LIKE :region
          AND SUBSTN LIKE :substn
        ORDER BY 1
    """, {"region": region, "substn": substn})

    devices = _gr_query(config_name, """
        SELECT DISTINCT DEVICE AS dist
        FROM eta_user.UNITS_STBY
        WHERE REGION <> 'NotSec'
          AND REGION LIKE :region
          AND SUBSTN LIKE :substn
          AND DEVTYP LIKE :devtyp
          AND DEVICE NOT IN ('BLOCK1', 'BLOCK2', 'SVS')
        ORDER BY 1
    """, {"region": region, "substn": substn, "devtyp": devtyp})

    data_rows, error = [], None
    try:
        data_rows = _gr_query(config_name, f"""
            SELECT stb.REGION, stb.SUBSTN, stb.DEVTYP, stb.DEVICE,
                   ROUND(d1.VALUE) AS before_val,
                   ROUND(d2.VALUE) AS after_val,
                   ROUND(r1.VALUE) AS resp1_val,
                   ROUND(r2.VALUE) AS resp2_val,
                   ROUND(r3.VALUE) AS resp3_val,
                   ROUND(d2.VALUE - d1.VALUE) AS delta1,
                   ROUND(r1.VALUE - d1.VALUE) AS delta2,
                   ROUND(r2.VALUE - d1.VALUE) AS delta3,
                   ROUND(r3.VALUE - d1.VALUE) AS delta4
            FROM eta_user.UNITS_STBY stb
            JOIN eta_user.ANL_2S_KEY k  ON k.SUBSTN = stb.SUBSTN
                                       AND k.DEVICE  = stb.DEVICE
            JOIN eta_user.ANL_2S    d1  ON d1.TABLE_INDEX = k.TABLE_INDEX
            JOIN eta_user.ANL_2S    d2  ON d2.TABLE_INDEX = k.TABLE_INDEX
            JOIN eta_user.ANL_2S    r1  ON r1.TABLE_INDEX = k.TABLE_INDEX
            JOIN eta_user.ANL_2S    r2  ON r2.TABLE_INDEX = k.TABLE_INDEX
            JOIN eta_user.ANL_2S    r3  ON r3.TABLE_INDEX = k.TABLE_INDEX
            WHERE stb.REGION <> 'NotSec'
              AND stb.REGION  LIKE :region
              AND stb.SUBSTN  LIKE :substn
              AND stb.DEVTYP  LIKE :devtyp
              AND stb.DEVICE  LIKE :device
              AND stb.DEVICE  NOT IN ('BLOCK1', 'BLOCK2', 'SVS')
              AND d1.HIST_TIMESTAMP = TO_DATE(:dbefore, '{_GR_ORA_FMT}')
              AND d2.HIST_TIMESTAMP = TO_DATE(:dafter,  '{_GR_ORA_FMT}')
              AND r1.HIST_TIMESTAMP = TO_DATE(:resp1,   '{_GR_ORA_FMT}')
              AND r2.HIST_TIMESTAMP = TO_DATE(:resp2,   '{_GR_ORA_FMT}')
              AND r3.HIST_TIMESTAMP = TO_DATE(:resp3,   '{_GR_ORA_FMT}')
              AND d1.value IS NOT NULL
            ORDER BY delta1 DESC, stb.REGION
        """, {"region": region, "substn": substn, "devtyp": devtyp, "device": device,
               "dbefore": dbefore, "dafter": dafter,
               "resp1": resp1, "resp2": resp2, "resp3": resp3})
    except Exception as exc:
        error = str(exc)
        logger.warning("governorresponse query failed: %s", exc)

    td1 = int(sum(r.get("delta1") or 0 for r in data_rows))
    td2 = int(sum(r.get("delta2") or 0 for r in data_rows))
    td3 = int(sum(r.get("delta3") or 0 for r in data_rows))
    td4 = int(sum(r.get("delta4") or 0 for r in data_rows))

    return render_template(
        "dataanalysis/governorresponse.html",
        region=region, substn=substn, devtyp=devtyp, device=device,
        dbefore=dbefore, dafter=dafter,
        resp1=resp1, resp2=resp2, resp3=resp3,
        dl_dbefore=dl_dbefore, dl_dafter=dl_dafter,
        dl_resp1=dl_resp1, dl_resp2=dl_resp2, dl_resp3=dl_resp3,
        freq_data=freq_data,
        regions=regions, substns=substns, devtyps=devtyps, devices=devices,
        data_rows=data_rows,
        td1=td1, td2=td2, td3=td3, td4=td4,
        error=error,
    )


# ---------------------------------------------------------------------------
# Units read-only viewers  (/units_stby, /units_stby_ana, /units_stby_pnt)
# ---------------------------------------------------------------------------

_RO_FILTER_COLS = ("REGION", "SUBSTN", "DEVTYP", "DEVICE", "ID")


def _ro_schema(config_name: str, tname: str) -> list[dict]:
    return db_query(config_name, """
        SELECT COLUMN_NAME, DATA_TYPE, DATA_LENGTH,
               DATA_PRECISION, DATA_SCALE, NULLABLE, COLUMN_ID
        FROM ALL_TAB_COLUMNS
        WHERE OWNER = 'ETA_USER' AND TABLE_NAME = :tname
        ORDER BY COLUMN_ID
    """, {"tname": tname})


def _ro_fetch(config_name: str, full_table: str, tname: str, order: str) -> list[dict]:
    cols     = _ro_schema(config_name, tname)
    col_set  = {r["column_name"] for r in cols}
    col_list = ", ".join(r["column_name"] for r in cols)

    where_parts, params = [], {}
    for col in _RO_FILTER_COLS:
        if col not in col_set:
            continue
        raw = request.args.get(col.lower(), "") or ""
        val = validate_like(raw) if raw else "%"
        # Contains-search: wrap plain text with % on both sides
        if val != "%" and "%" not in val and "_" not in val:
            val = f"%{val}%"
        where_parts.append(f"{col} LIKE :{col.lower()}_f")
        params[f"{col.lower()}_f"] = val

    where = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""
    return db_query(config_name, f"""
        SELECT {col_list} FROM {full_table}
        {where}
        ORDER BY {order}
    """, params)


# ── /units_stby ──────────────────────────────────────────────────────────

@da_bp.route("/units_stby")
@login_required
def units_stby():
    return render_template("dataanalysis/units_ro.html",
        page_title="Units Standby",
        api_schema_url=url_for("dataanalysis.units_stby_schema"),
        api_rows_url=url_for("dataanalysis.units_stby_rows"),
        filter_defs=[
            {"id": "region", "label": "Region",     "width": 100},
            {"id": "substn", "label": "Substation",  "width": 120},
            {"id": "devtyp", "label": "Dev Type",    "width": 100},
            {"id": "device", "label": "Device",      "width": 130},
        ],
    )

@da_bp.route("/units_stby/api/schema")
@login_required
def units_stby_schema():
    return jsonify({"columns": _ro_schema(_db(), "UNITS_STBY")})

@da_bp.route("/units_stby/api/rows")
@login_required
def units_stby_rows():
    rows = _ro_fetch(_db(), "eta_user.UNITS_STBY", "UNITS_STBY",
                     "REGION, SUBSTN, DEVTYP, DEVICE")
    return jsonify({"success": True, "data": rows, "count": len(rows)})


# ── /units_stby_ana ──────────────────────────────────────────────────────

@da_bp.route("/units_stby_ana")
@login_required
def units_stby_ana():
    return render_template("dataanalysis/units_ro.html",
        page_title="Units Standby ANA",
        api_schema_url=url_for("dataanalysis.units_stby_ana_schema"),
        api_rows_url=url_for("dataanalysis.units_stby_ana_rows"),
        filter_defs=[
            {"id": "region", "label": "Region",     "width": 100},
            {"id": "substn", "label": "Substation",  "width": 120},
            {"id": "devtyp", "label": "Dev Type",    "width": 100},
            {"id": "device", "label": "Device",      "width": 130},
            {"id": "id",     "label": "ID",          "width":  80},
        ],
    )

@da_bp.route("/units_stby_ana/api/schema")
@login_required
def units_stby_ana_schema():
    return jsonify({"columns": _ro_schema(_db(), "UNITS_STBY_ANA")})

@da_bp.route("/units_stby_ana/api/rows")
@login_required
def units_stby_ana_rows():
    rows = _ro_fetch(_db(), "eta_user.UNITS_STBY_ANA", "UNITS_STBY_ANA",
                     "REGION, SUBSTN, DEVTYP, DEVICE, ID")
    return jsonify({"success": True, "data": rows, "count": len(rows)})


# ── /units_stby_pnt ──────────────────────────────────────────────────────

@da_bp.route("/units_stby_pnt")
@login_required
def units_stby_pnt():
    return render_template("dataanalysis/units_ro.html",
        page_title="Units Standby PNT",
        api_schema_url=url_for("dataanalysis.units_stby_pnt_schema"),
        api_rows_url=url_for("dataanalysis.units_stby_pnt_rows"),
        filter_defs=[
            {"id": "region", "label": "Region",     "width": 100},
            {"id": "substn", "label": "Substation",  "width": 120},
            {"id": "devtyp", "label": "Dev Type",    "width": 100},
            {"id": "device", "label": "Device",      "width": 130},
            {"id": "id",     "label": "ID",          "width":  80},
        ],
    )

@da_bp.route("/units_stby_pnt/api/schema")
@login_required
def units_stby_pnt_schema():
    return jsonify({"columns": _ro_schema(_db(), "UNITS_STBY_PNT")})

@da_bp.route("/units_stby_pnt/api/rows")
@login_required
def units_stby_pnt_rows():
    rows = _ro_fetch(_db(), "eta_user.UNITS_STBY_PNT", "UNITS_STBY_PNT",
                     "REGION, SUBSTN, DEVTYP, DEVICE, ID")
    return jsonify({"success": True, "data": rows, "count": len(rows)})


# ---------------------------------------------------------------------------
# ANL_2S viewer  (/dataanalysis/anl_2s)
# ---------------------------------------------------------------------------

_ANL2S_MAX_ROWS = 5000


@da_bp.route("/anl_2s")
@login_required
def anl_2s():
    now_utc3    = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=3)
    default_dt  = now_utc3.strftime("%Y-%m-%dT%H:00")   # e.g. 2026-05-17T14:00
    return render_template("dataanalysis/anl_2s.html", default_dt=default_dt)


@da_bp.route("/anl_2s/api/rows")
@login_required
def anl_2s_rows():
    config_name = _db()

    now_utc3   = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=3)
    default_dt = now_utc3.strftime("%Y-%m-%dT%H:00")
    dt_param   = (request.args.get("dt", default_dt) or default_dt).replace("T", " ")

    def _contains(col_arg):
        raw = request.args.get(col_arg, "") or ""
        val = validate_like(raw) if raw else "%"
        if val != "%" and "%" not in val and "_" not in val:
            val = f"%{val}%"
        return val

    substn_f = _contains("substn")
    devtyp_f = _contains("devtyp")
    device_f = _contains("device")
    id_f     = _contains("id")

    _sql = """
        SELECT * FROM (
            SELECT TO_CHAR(a.HIST_TIMESTAMP, 'DD-MON-YY HH24:MI:SS') AS DATE_TIME,
                   b.SUBSTN, b.DEVTYP, b.DEVICE, b.ID,
                   ROUND(a.VALUE, 4) AS VALUE
            FROM eta_user.ANL_2S a
            JOIN eta_user.ANL_2S_KEY b ON a.TABLE_INDEX = b.TABLE_INDEX
            WHERE a.HIST_TIMESTAMP >= TRUNC(TO_DATE(:dt_f, 'YYYY-MM-DD HH24:MI'), 'HH')
              AND a.HIST_TIMESTAMP <  TRUNC(TO_DATE(:dt_f, 'YYYY-MM-DD HH24:MI'), 'HH') + 1/24
              AND b.SUBSTN LIKE :substn_f
              AND b.DEVTYP LIKE :devtyp_f
              AND b.DEVICE LIKE :device_f
              AND b.ID     LIKE :id_f
            ORDER BY a.HIST_TIMESTAMP DESC, b.SUBSTN, b.DEVICE, b.ID
        ) WHERE ROWNUM <= :max_rows
    """
    _params = {
        "dt_f":     dt_param,
        "substn_f": substn_f,
        "devtyp_f": devtyp_f,
        "device_f": device_f,
        "id_f":     id_f,
        "max_rows": _ANL2S_MAX_ROWS,
    }
    logger.info("anl_2s_rows SQL: %s", _sql.strip())
    logger.info("anl_2s_rows params: %s", _params)

    try:
        rows = db_query(config_name, _sql, _params)
    except Exception as exc:
        logger.exception("anl_2s_rows query failed")
        return jsonify({"success": False, "error": str(exc), "count": 0, "data": [], "truncated": False}), 200

    truncated = len(rows) == _ANL2S_MAX_ROWS
    return jsonify({
        "success":   True,
        "data":      rows,
        "count":     len(rows),
        "truncated": truncated,
    })
