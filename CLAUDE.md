# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Flask app that is a migration of the legacy ASP.NET 2.0 `/dataanalysis` module, connecting to the same Oracle production database via `oracledb` (thin mode). Deployed on IIS via `wfastcgi`.

## Commands

**Run locally (development):**
```bat
.venv\Scripts\activate
python app.py
```

**Install dependencies:**
```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

**IIS registration (run as Administrator):**
```bat
wfastcgi-enable
iisreset
```

There are no automated tests in this project.

## Required environment variables

| Variable | Purpose |
|----------|---------|
| `FLASK_SECRET_KEY` | Flask session signing key |
| `DB_PROD_PASSWORD` / `DB_REPLICA_PASSWORD` / `DB_IPAD_PASSWORD` | Oracle passwords per DB |
| `DB_PROD_DSN` / `DB_REPLICA_DSN` / `DB_IPAD_DSN` | TNS names (`NCCEHIS_APP`, `stbrhs`, `stbbdb`) |

Optional tunables: `SQL_COMMAND_TIMEOUT` (default 600 s), `MAX_RECS` (default 110000), `DB_POOL_MIN/MAX/INCREMENT`.

## Architecture

**Application factory** — `app.py:create_app()` initializes connection pools, registers blueprints, and wires up error handlers. The module-level `app = create_app()` is what wfastcgi imports.

**Config** — `config.py:Config` reads all settings from environment variables at import time. `Config.DB_CONFIGS` is a dict keyed by display name (`"Production"`, `"Replica"`, `"Ipad"`).

**Connection pool layer** — `db/connection.py` owns a module-level `_pools` dict keyed by config name. `init_pools()` is called once at startup. The two public helpers are:
- `query()` — SELECT, returns `list[dict]` with lowercase keys
- `execute()` — INSERT/UPDATE/DELETE, auto-commits, returns rowcount
- `authenticate()` — one-shot direct connect to verify credentials (bypasses pools, used only at login)

**Auth** — `routes/auth.py`. Login posts username/password/database; the route calls `db.connection.authenticate()` against the chosen DSN. On success it writes `config_name`, `username`, and `timezone_id` into the Flask session. All protected routes use the `@login_required` decorator (defined in `routes/dataanalysis.py`) which checks for `config_name` in `session`. `_db()` is a private helper that returns `session["config_name"]` for passing to every DB call.

**Data routes** — `routes/dataanalysis.py` is one blueprint (`da_bp`) registered at `/dataanalysis`. Each route maps 1-to-1 with a legacy ASPX page (noted in the file comments) and calls Oracle queries directly, passing results straight to Jinja2 templates.

**Service layer** — two modules called by routes:
- `services/recording_service.py` — queries the `RDR_*` schema tables that drive the landing page (recording definitions, saved queries, table columns). Also exposes `is_registered_table()`, which is the whitelist check used before any dynamic table name appears in SQL.
- `services/query_service.py` — `fetch_tabular()` / `export_csv()` for the historical query pipeline (`/histresults`). Always calls `is_registered_table()` then `validate_identifier()` before interpolating a table name into SQL.

**Input validation** — `utils/sanitize.py`:
- `validate_identifier()` — whitelist regex for Oracle identifiers; raises `ValueError` on failure
- `validate_like()` — restricts LIKE patterns to `[A-Za-z0-9%_ -]`; returns `%` on failure
- `validate_in_flag()` — restricts IN-clause flag values to `"0"`, `"1"`, or `"0,1"`

## SQL safety rules

All queries must use `oracledb` named bind parameters (`:name`). The only safe exceptions are:
- Table names — must pass `is_registered_table()` + `validate_identifier()` first
- `IN (...)` flags (ONLN/STANDBY) — must pass `validate_in_flag()` first
- LIKE patterns — must pass `validate_like()` first

Never interpolate arbitrary user input into SQL strings.

## Templates

Jinja2 templates live in `templates/`. The `dataanalysis/` sub-folder mirrors the route structure. `base.html` is the shared layout. Chart.js is used in `dropsdetail.html` for incident charts.
