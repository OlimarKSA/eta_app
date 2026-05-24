import logging

from flask import (
    Blueprint, flash, redirect, render_template,
    request, session, url_for,
)

from config import Config
from db.connection import authenticate

auth_bp = Blueprint("auth", __name__)
logger  = logging.getLogger(__name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username    = request.form.get("username", "").strip()
        password    = request.form.get("password", "")
        timezone_id = request.form.get("timezone", "21")
        config_name = "Production"

        dsn = Config.DB_CONFIGS[config_name]["dsn"]
        ok, reason = authenticate(dsn, username, password)
        if ok:
            session.clear()
            session["username"]    = username
            session["config_name"] = config_name
            session["timezone_id"] = timezone_id
            logger.info("Login OK  user=%s ip=%s", username, request.remote_addr)
            return redirect(url_for("dataanalysis.dashboard"))

        if reason == "invalid_credentials":
            flash("Invalid username or password.")
        else:
            flash("Cannot connect to the database. Please try again later or contact the administrator.")
        logger.warning("Login FAIL reason=%s user=%s ip=%s", reason, username, request.remote_addr)

    return render_template("login.html")


@auth_bp.route("/logout")
def logout():
    username = session.get("username", "unknown")
    session.clear()
    logger.info("Logout user=%s", username)
    return redirect(url_for("auth.login"))
