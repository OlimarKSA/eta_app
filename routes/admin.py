"""
Admin routes: /db_schema, /db_admin.

/db_schema  — Oracle schema browser filtered to specific owners, shown per-tab.
/db_admin   — Interactive SQL editor (SELECT / UPDATE / DESCRIBE).
"""

import datetime
import logging
from decimal import Decimal
from functools import wraps

import oracledb
from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

from db.connection import execute as db_execute, get_connection

admin_bp = Blueprint("admin", __name__)
logger   = logging.getLogger(__name__)

_MAX_ROWS = 5000  # hard cap for db_admin SELECT results

# Only these Oracle schema owners are shown in the schema browser.
# Adjust if the production usernames differ.
_TARGET_OWNERS = ("ETA_USER", "ETA_MASTER", "WEBREP")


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
# JSON serialiser for Oracle types
# ---------------------------------------------------------------------------

def _safe(val):
    """Convert Oracle-specific types to JSON-serialisable values."""
    if val is None:
        return None
    if isinstance(val, (int, float, bool, str)):
        return val
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime.datetime, datetime.date)):
        return val.isoformat()
    if hasattr(val, "read"):          # CLOB / BLOB
        try:
            return val.read()
        except Exception:
            return "<LOB>"
    return str(val)


def _fetch(conn, sql, params=None, max_rows=None):
    """Execute SQL on an open connection, return (cols, rows)."""
    with conn.cursor() as cur:
        cur.callTimeout = 30_000
        cur.execute(sql, params or {})
        if cur.description is None:
            return [], []
        cols = [d[0] for d in cur.description]
        raw  = cur.fetchmany(max_rows) if max_rows else cur.fetchall()
        rows = [{c: _safe(v) for c, v in zip(cols, r)} for r in raw]
        return cols, rows


# ---------------------------------------------------------------------------
# /db_schema
# ---------------------------------------------------------------------------

@admin_bp.route("/db_schema")
@login_required
def db_schema():
    return render_template("admin/db_schema.html", owners=list(_TARGET_OWNERS))


@admin_bp.route("/db_schema/api")
@login_required
def db_schema_api():
    """
    Return schema grouped by owner:
      { "ETA_USER": {"TABLE": [col_dict, ...]}, "ETA_MASTER": {...}, ... }
    """
    config_name = _db()

    # Named binds for the IN clause — Oracle oracledb requires individual params
    owner_binds = {f"o{i}": o for i, o in enumerate(_TARGET_OWNERS)}
    owner_in    = ", ".join(f":{k}" for k in owner_binds)

    with get_connection(config_name) as conn:

        # ── Tables ────────────────────────────────────────────────────────
        _, tables = _fetch(conn, f"""
            SELECT OWNER, TABLE_NAME, NUM_ROWS
            FROM ALL_TABLES
            WHERE OWNER IN ({owner_in})
            ORDER BY OWNER, TABLE_NAME
        """, params=owner_binds)

        # ── Primary keys ──────────────────────────────────────────────────
        _, pks = _fetch(conn, f"""
            SELECT cc.OWNER, cc.TABLE_NAME, cc.COLUMN_NAME
            FROM ALL_CONSTRAINTS c
            JOIN ALL_CONS_COLUMNS cc
              ON c.CONSTRAINT_NAME = cc.CONSTRAINT_NAME
             AND c.OWNER           = cc.OWNER
            WHERE c.CONSTRAINT_TYPE = 'P'
              AND c.OWNER IN ({owner_in})
        """, params=owner_binds)
        pk_set = {(r["OWNER"], r["TABLE_NAME"], r["COLUMN_NAME"]) for r in pks}

        # ── Columns — DATA_DEFAULT is LONG in Oracle 11g; never wrap in
        #              SQL functions (NVL/COALESCE) → ORA-00997 ───────────
        _, cols = _fetch(conn, f"""
            SELECT atc.OWNER, atc.TABLE_NAME, atc.COLUMN_NAME,
                   atc.DATA_TYPE, atc.DATA_LENGTH,
                   atc.DATA_PRECISION, atc.DATA_SCALE,
                   atc.NULLABLE, atc.DATA_DEFAULT, atc.COLUMN_ID
            FROM ALL_TAB_COLUMNS atc
            WHERE atc.OWNER IN ({owner_in})
            ORDER BY atc.OWNER, atc.TABLE_NAME, atc.COLUMN_ID
        """, params=owner_binds)

    # ── Build response: { owner: { table: [col_dict, ...] } } ────────────
    schema: dict = {o: {} for o in _TARGET_OWNERS}

    for t in tables:
        owner = t["OWNER"]
        tname = t["TABLE_NAME"]
        if owner in schema:
            schema[owner][tname] = []

    for c in cols:
        owner = c["OWNER"]
        tname = c["TABLE_NAME"]
        if owner not in schema or tname not in schema[owner]:
            continue

        dtype = c["DATA_TYPE"] or ""
        if c["DATA_PRECISION"] is not None:
            dtype += f"({c['DATA_PRECISION']},{int(c['DATA_SCALE'] or 0)})"
        elif c["DATA_TYPE"] in ("VARCHAR2", "CHAR", "NVARCHAR2", "NCHAR"):
            dtype += f"({c['DATA_LENGTH']})"

        is_pk  = (owner, tname, c["COLUMN_NAME"]) in pk_set
        # DATA_DEFAULT is LONG — may come back as str or None; strip safely
        default = (c["DATA_DEFAULT"] or "").strip() if c["DATA_DEFAULT"] else "NULL"

        schema[owner][tname].append({
            "field":   c["COLUMN_NAME"],
            "type":    dtype,
            "null":    "YES" if c["NULLABLE"] == "Y" else "NO",
            "key":     "PRI" if is_pk else "",
            "default": default,
        })

    return jsonify(schema)


# ---------------------------------------------------------------------------
# /db_admin
# ---------------------------------------------------------------------------

@admin_bp.route("/db_admin")
@login_required
def db_admin():
    return render_template("admin/db_admin.html")


@admin_bp.route("/db_admin/execute", methods=["POST"])
@login_required
def db_admin_execute():
    config_name = _db()
    data        = request.get_json(force=True, silent=True) or {}
    sql         = (data.get("query") or "").strip().rstrip(";")

    if not sql:
        return jsonify({"success": False, "error": "No query provided."}), 400

    tokens     = sql.split()
    first_word = tokens[0].upper()

    BLOCKED = {"DROP", "CREATE", "ALTER", "TRUNCATE", "DELETE",
               "GRANT", "REVOKE", "FLASHBACK", "PURGE"}
    if first_word in BLOCKED:
        return jsonify({
            "success": False,
            "error":   f"{first_word} statements are not permitted in this interface.",
        }), 403

    # ── DESCRIBE / DESC ───────────────────────────────────────────────────
    # Oracle 11g: DATA_DEFAULT in ALL_TAB_COLUMNS is LONG — selecting it raw
    # avoids ORA-00997 (illegal use of LONG datatype) that NVL/COALESCE cause.
    if first_word in ("DESCRIBE", "DESC"):
        if len(tokens) < 2:
            return jsonify({
                "success": False,
                "error":   "Usage: DESCRIBE <table>  or  DESCRIBE <schema>.<table>",
            }), 400

        raw_name = tokens[1].rstrip(";").upper()
        if "." in raw_name:
            owner, tname = raw_name.split(".", 1)
            owner_clause = "AND atc.OWNER = :owner"
            params       = {"tname": tname, "owner": owner}
        else:
            owner_clause = ""
            params       = {"tname": raw_name}

        desc_sql = f"""
            SELECT
                atc.COLUMN_NAME  AS COLUMN_NAME,
                atc.DATA_TYPE
                    || CASE
                         WHEN atc.DATA_PRECISION IS NOT NULL
                           THEN '(' || atc.DATA_PRECISION
                                || ',' || NVL(atc.DATA_SCALE, 0) || ')'
                         WHEN atc.DATA_TYPE IN
                              ('VARCHAR2','CHAR','NVARCHAR2','NCHAR')
                           THEN '(' || atc.DATA_LENGTH || ')'
                         ELSE ''
                       END       AS DATA_TYPE,
                CASE WHEN atc.NULLABLE = 'Y'
                     THEN 'YES' ELSE 'NOT NULL'
                END              AS NULLABLE,
                atc.DATA_DEFAULT AS DATA_DEFAULT,
                atc.OWNER        AS OWNER
            FROM ALL_TAB_COLUMNS atc
            WHERE atc.TABLE_NAME = :tname
              {owner_clause}
            ORDER BY atc.COLUMN_ID
        """
        try:
            with get_connection(config_name) as conn:
                cols, rows = _fetch(conn, desc_sql, params=params)
            if not rows:
                return jsonify({
                    "success": False,
                    "error":   f"Table '{raw_name}' not found or not accessible.",
                }), 404
            # Normalise DATA_DEFAULT (LONG) — already extracted as str by _safe()
            for r in rows:
                if r.get("DATA_DEFAULT") is None:
                    r["DATA_DEFAULT"] = "NULL"
                else:
                    r["DATA_DEFAULT"] = str(r["DATA_DEFAULT"]).strip()
            return jsonify({
                "success":   True,
                "data":      rows,
                "columns":   cols,
                "row_count": len(rows),
                "truncated": False,
                "message":   f"DESCRIBE {raw_name} — {len(rows)} columns",
            })
        except oracledb.DatabaseError as e:
            logger.warning("DESCRIBE error user=%s table=%s: %s",
                           session.get("username"), raw_name, e)
            return jsonify({"success": False, "error": str(e)}), 400

    # ── SELECT ────────────────────────────────────────────────────────────
    try:
        if first_word == "SELECT":
            with get_connection(config_name) as conn:
                cols, rows = _fetch(conn, sql, max_rows=_MAX_ROWS)
            truncated = len(rows) == _MAX_ROWS
            return jsonify({
                "success":   True,
                "data":      rows,
                "columns":   cols,
                "row_count": len(rows),
                "truncated": truncated,
                "message":   (
                    f"{len(rows):,} rows returned"
                    + (f" (limited to {_MAX_ROWS:,})" if truncated else "")
                ),
            })
        # ── UPDATE / INSERT / MERGE ───────────────────────────────────────
        else:
            rowcount = db_execute(config_name, sql)
            return jsonify({
                "success":   True,
                "data":      None,
                "row_count": rowcount,
                "message":   f"Query executed. {rowcount:,} rows affected.",
            })

    except oracledb.DatabaseError as e:
        logger.warning("db_admin SQL error user=%s: %s", session.get("username"), e)
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        logger.exception("db_admin unexpected error")
        return jsonify({"success": False, "error": str(e)}), 500
