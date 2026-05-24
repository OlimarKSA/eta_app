import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Point oracledb thin mode to the tnsnames.ora bundled with the app,
# unless the caller has already set TNS_ADMIN explicitly.
if not os.environ.get("TNS_ADMIN"):
    os.environ["TNS_ADMIN"] = str(Path(__file__).parent)


class Config:
    SECRET_KEY = os.environ.get("FLASK_SECRET_KEY", "dev-only-replace-in-production")

    DB_CONFIGS = {
        "Production": {
            "user":     os.environ.get("DB_PROD_USER",     "eta_master"),
            "password": os.environ.get("DB_PROD_PASSWORD", ""),
            "dsn":      os.environ.get("DB_PROD_DSN",      "NCCEHIS_APP"),
        },
    }

    AVAILABLE_CONFIGS = list(DB_CONFIGS.keys())

    SQL_TIMEOUT      = int(os.environ.get("SQL_COMMAND_TIMEOUT", 600))
    MAX_RECS         = int(os.environ.get("MAX_RECS",            110000))
    KEY_SEPARATOR    = os.environ.get("KEY_SEPARATOR",  ".")
    SHOW_CONFIG_NAME = os.environ.get("SHOW_CONFIG_NAME", "1") == "1"

    # Oracle connection pool sizes
    POOL_MIN       = int(os.environ.get("DB_POOL_MIN",       1))
    POOL_MAX       = int(os.environ.get("DB_POOL_MAX",       5))
    POOL_INCREMENT = int(os.environ.get("DB_POOL_INCREMENT", 1))
