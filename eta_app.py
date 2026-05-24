import os
import logging

from flask import Flask, redirect, url_for

from config import Config
from db.connection import init_pools, close_pools
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.dataanalysis import da_bp


def _configure_logging(app: Flask) -> None:
    log_path = os.path.join(os.path.dirname(__file__), "eta_app.log")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


def create_app() -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)

    _configure_logging(app)
    logger = logging.getLogger(__name__)

    # ------------------------------------------------------------------ #
    # Blueprints
    # ------------------------------------------------------------------ #
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(da_bp, url_prefix="/dataanalysis")

    @app.route("/")
    def index():
        return redirect(url_for("dataanalysis.default"))

    # ------------------------------------------------------------------ #
    # Error handlers
    # ------------------------------------------------------------------ #
    @app.errorhandler(404)
    def not_found(e):
        return {"error": "Not found"}, 404

    @app.errorhandler(500)
    def server_error(e):
        logger.exception("Unhandled server error")
        return {"error": "Internal server error"}, 500

    # ------------------------------------------------------------------ #
    # DB pools
    # ------------------------------------------------------------------ #
    with app.app_context():
        init_pools(app.config)

    @app.teardown_appcontext
    def _teardown(_exc):
        pass  # pools are long-lived; close_pools() called on shutdown

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=False, host="0.0.0.0", port=5000)
