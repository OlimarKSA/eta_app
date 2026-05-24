# eta_app — e-terraarchive Data Analysis (Python)

A Flask-based migration of the legacy ASP.NET 2.0 `/dataanalysis` module,
connecting to the same Oracle production database via `oracledb` (thin mode).

---

## Prerequisites

| Requirement | Notes |
|-------------|-------|
| Python 3.11+ | Tested with 3.11 and 3.12 |
| Oracle Instant Client | Required for thick mode; **not** needed for thin mode (default) |
| IIS with FastCGI | `wfastcgi-enable` must be run as Administrator |
| Oracle TNS names | `NCCEHIS_APP`, `stbrhs`, `stbbdb` must resolve on the server |

---

## 1 · Install dependencies

```bat
cd C:\inetpub\wwwroot\eta_app
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

---

## 2 · Set environment variables

**Never** store Oracle passwords in `web.config` or source control.
Set them as Windows System environment variables or via IIS:

| Variable | Description | Example |
|----------|-------------|---------|
| `FLASK_SECRET_KEY` | Random secret for Flask sessions | `openssl rand -hex 32` |
| `DB_PROD_PASSWORD` | Password for Production Oracle DB | `••••••••` |
| `DB_REPLICA_PASSWORD` | Password for Replica Oracle DB | `••••••••` |
| `DB_IPAD_PASSWORD` | Password for Ipad Oracle DB | `••••••••` |
| `DB_PROD_DSN` | TNS name or Easy Connect string | `NCCEHIS_APP` |
| `DB_REPLICA_DSN` | TNS name | `stbrhs` |
| `DB_IPAD_DSN` | TNS name | `stbbdb` |

### Setting via IIS Manager (recommended)
1. Open **IIS Manager** → select the site → **Configuration Editor**
2. Navigate to `system.webServer/fastCgi`
3. Select the Python process → **environmentVariables** → add each variable

### Setting via Windows Environment Variables (simpler for development)
```bat
setx DB_PROD_PASSWORD "your_password" /M
setx FLASK_SECRET_KEY "your_random_key" /M
```
Restart IIS after setting system-level variables: `iisreset`

---

## 3 · Register FastCGI with IIS

```bat
# Run as Administrator
wfastcgi-enable
```

Update `web.config` → `scriptProcessor` with the actual Python paths:
```xml
scriptProcessor="C:\Python311\python.exe|C:\Python311\Lib\site-packages\wfastcgi.py"
```

---

## 4 · Run locally (development)

```bat
.venv\Scripts\activate
python app.py
# → http://localhost:5000
```

---

## Application Routes

| URL | Legacy page | Description |
|-----|-------------|-------------|
| `/` | — | Redirects to `/dataanalysis/` |
| `/login` | `default.aspx` | Login with Oracle credentials |
| `/logout` | — | Clear session |
| `/dataanalysis/` | `default.aspx` | Recording definitions + saved queries |
| `/dataanalysis/histquery` | `histquery.aspx` | Query builder (time range + format) |
| `/dataanalysis/histresults` | `histresults.aspx` | Tabular / chart / CSV export |
| `/dataanalysis/drops` | `drops.aspx` | MW drops monitor (auto-refresh 10 s) |
| `/dataanalysis/dropsdetail` | `dropsdetail.aspx` | Incident detail with Chart.js charts |
| `/dataanalysis/quality` | `quality.aspx` | Data quality by substation |
| `/dataanalysis/units` | `units_eta.aspx` | Units standby status + reserve editing |
| `/dataanalysis/lf` | `lf.aspx` | Load forecast (Production only) |
| `/dataanalysis/opa` | `opa.aspx` | OPA loads last 24 h |
| `/dataanalysis/voltage-level` | `VoltageLevel.aspx` | Voltage levels by region/kV |

---

## File Structure

```
eta_app/
├── app.py                    # Flask factory + entry point
├── config.py                 # All settings from environment variables
├── requirements.txt
├── web.config                # IIS FastCGI configuration
├── db/
│   └── connection.py         # Oracle pool manager + query helpers
├── routes/
│   ├── auth.py               # /login  /logout
│   └── dataanalysis.py       # All /dataanalysis/* routes
├── services/
│   ├── recording_service.py  # Mirrors LoginInfo.getRecordingDefs()
│   └── query_service.py      # Mirrors eterraarchive.jsp.Query
├── utils/
│   └── sanitize.py           # Input validation helpers
└── templates/
    ├── base.html
    ├── login.html
    └── dataanalysis/
        ├── default.html
        ├── histquery.html
        ├── histtabular.html
        ├── drops.html
        ├── dropsdetail.html
        ├── quality.html
        ├── units.html
        ├── lf.html
        ├── opa.html
        └── voltage_level.html
```

---

## Security improvements over the legacy ASP.NET app

| Issue in legacy | How it is fixed |
|-----------------|-----------------|
| SQL built by string concatenation throughout | All queries use `oracledb` named bind parameters (`:name`) |
| `cold=` / `hot=` URL parameters injected directly into UPDATE SQL | `units_update` route extracts REGION/SUBSTN/DEVTYP/DEVICE fields individually and binds each as a parameter |
| Passwords stored in `web.config` plain-text | Passwords only via environment variables; `web.config` contains placeholders |
| LIKE / IN clause values from URL not validated | `validate_like()` and `validate_in_flag()` in `utils/sanitize.py` |
| Table names from URL inserted into SQL | `is_registered_table()` whitelist check + `validate_identifier()` before use |
| No CSRF protection | Flask session cookies are `HttpOnly`; add `flask-wtf` for full CSRF if needed |

---

## Logging

Application logs to `eta_app.log` in the application directory and to stdout
(visible in IIS FastCGI logs).  Set `level=logging.DEBUG` in `app.py` for
verbose Oracle query tracing during development.
