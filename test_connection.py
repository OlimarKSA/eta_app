"""
Oracle connection probe + full DB structure export.
Connects using the configured Production DSN, verifies RDR_TABLE access,
then dumps all accessible tables and their columns to DB_Structure.txt.

Usage:  python test_connection.py
"""
import os
import socket
from dotenv import load_dotenv
import oracledb

load_dotenv()

_client_dir = os.environ.get("ORACLE_CLIENT_DIR", "").strip()
if _client_dir:
    try:
        oracledb.init_oracle_client(lib_dir=_client_dir)
        print(f"Thick mode enabled: {_client_dir}")
    except Exception as e:
        print(f"Thick mode warning: {e}")
else:
    print("Thin mode (set ORACLE_CLIENT_DIR in .env for Oracle 11g)")

USER     = os.environ.get("DB_PROD_USER",     "eta_master")
PASSWORD = os.environ.get("DB_PROD_PASSWORD", "")

CANDIDATES = [
    os.environ.get("DB_PROD_DSN", "NCCEHIS_APP"),
    "172.18.1.6:1521/NCCEHIS",
]
seen = set()
CANDIDATES = [d for d in CANDIDATES if not (d in seen or seen.add(d))]

OUTPUT_FILE = os.path.join(os.path.dirname(__file__), "DB_Structure.txt")


def check_port(host, port, timeout=5):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def try_connect(dsn):
    try:
        conn = oracledb.connect(user=USER, password=PASSWORD, dsn=dsn)
        return conn, conn.version, None
    except oracledb.DatabaseError as e:
        code = e.args[0].code if e.args else 0
        return None, None, f"ORA-{code:05d}: {e.args[0].message.strip() if e.args else e}"


def fetch_all(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params or {})
        cols = [d[0].lower() for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


# ---------------------------------------------------------------------------
# Connection probe
# ---------------------------------------------------------------------------
print("=" * 65)
print("  Oracle Production Connection Test")
print(f"  User: {USER}")
print("=" * 65)

conn = None
used_dsn = None

for dsn in CANDIDATES:
    print(f"\n  DSN: {dsn}")
    if ":" in dsn and "/" in dsn:
        host = dsn.split(":")[0]
        port = int(dsn.split(":")[1].split("/")[0])
        reachable = check_port(host, port)
        print(f"  Port {port} on {host}: {'reachable' if reachable else 'NOT reachable'}")
        if not reachable:
            print("  Skipping.")
            continue
    else:
        print("  (tnsnames DSN — skipping port pre-check)")

    c, ver, err = try_connect(dsn)
    if c:
        print(f"  Auth:    OK  (Oracle {ver})")
        conn = c
        used_dsn = dsn
        break
    else:
        print(f"  FAILED:  {err}")

if not conn:
    print("\n  No working connection found. Exiting.")
    print("=" * 65)
    raise SystemExit(1)

# ---------------------------------------------------------------------------
# Verify RDR_TABLE access
# ---------------------------------------------------------------------------
try:
    rows = fetch_all(conn, "SELECT COUNT(*) AS cnt FROM RDR_TABLE")
    print(f"  RDR_TABLE: accessible ({rows[0]['cnt']} rows)")
except oracledb.DatabaseError as e:
    print(f"  RDR_TABLE: NOT accessible — {e}")

print()

# ---------------------------------------------------------------------------
# Discover tables: owned by this user + any RDR_* tables in other schemas
# ---------------------------------------------------------------------------
print("  Fetching table list ...")

tables_sql = """
SELECT OWNER, TABLE_NAME
FROM ALL_TABLES
WHERE OWNER = USER
   OR TABLE_NAME LIKE 'RDR_%'
ORDER BY OWNER, TABLE_NAME
"""
tables = fetch_all(conn, tables_sql)
print(f"  Found {len(tables)} tables.")

# ---------------------------------------------------------------------------
# Fetch columns for every table
# ---------------------------------------------------------------------------
cols_sql = """
SELECT COLUMN_NAME, DATA_TYPE, DATA_LENGTH, DATA_PRECISION, DATA_SCALE,
       NULLABLE, DATA_DEFAULT
FROM ALL_TAB_COLUMNS
WHERE OWNER = :owner AND TABLE_NAME = :tname
ORDER BY COLUMN_ID
"""

structure = {}   # (owner, table_name) -> [col_dict, ...]

for t in tables:
    key = (t["owner"], t["table_name"])
    cols = fetch_all(conn, cols_sql, {"owner": t["owner"], "tname": t["table_name"]})
    structure[key] = cols

conn.close()

# ---------------------------------------------------------------------------
# Write DB_Structure.txt
# ---------------------------------------------------------------------------
lines = []
lines.append("=" * 72)
lines.append(f"  Oracle DB Structure")
lines.append(f"  DSN:  {used_dsn}")
lines.append(f"  User: {USER}")
lines.append(f"  Tables: {len(structure)}")
lines.append("=" * 72)

current_owner = None
for (owner, tname), cols in structure.items():
    if owner != current_owner:
        lines.append(f"\n{'─' * 72}")
        lines.append(f"  SCHEMA: {owner}")
        lines.append(f"{'─' * 72}")
        current_owner = owner

    lines.append(f"\n  TABLE: {tname}  ({len(cols)} columns)")
    lines.append(f"  {'Column':<35} {'Type':<20} {'Null':<5} Default")
    lines.append(f"  {'-'*35} {'-'*20} {'-'*5} -------")
    for col in cols:
        dtype = col["data_type"]
        if col["data_precision"] is not None:
            dtype += f"({col['data_precision']},{col['data_scale']})"
        elif col["data_length"] and col["data_type"] in ("VARCHAR2", "CHAR", "NVARCHAR2", "NCHAR"):
            dtype += f"({col['data_length']})"
        nullable = "Y" if col["nullable"] == "Y" else "N"
        default  = (col["data_default"] or "").strip()[:30]
        lines.append(f"  {col['column_name']:<35} {dtype:<20} {nullable:<5} {default}")

lines.append("\n" + "=" * 72)

output = "\n".join(lines)

with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
    f.write(output)

print(output)
print(f"\n  Structure written to: {OUTPUT_FILE}")
print("=" * 65)
