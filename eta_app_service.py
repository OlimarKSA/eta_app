"""
eta_app_service.py — Windows Service for e-terraarchive eta_app.

Runs the Flask application under waitress so it can be managed by the
Windows Service Control Manager (SCM) independently of IIS.

REQUIREMENTS (run once as Administrator):
  pip install pywin32 waitress
  python -m pywin32_postinstall -install

USAGE (Command Prompt as Administrator):
  python eta_app_service.py install    Install the service
  python eta_app_service.py start      Start the service
  python eta_app_service.py stop       Stop the service
  python eta_app_service.py restart    Restart the service
  python eta_app_service.py remove     Remove / uninstall the service
  python eta_app_service.py status     Show current service status
  python eta_app_service.py debug      Run in foreground (testing only)

ENV OVERRIDES (set in Windows environment or .env):
  SERVICE_HOST     Bind address      (default: 0.0.0.0)
  SERVICE_PORT     TCP port          (default: 5000)
  SERVICE_THREADS  waitress threads  (default: 8)
"""

import gzip
import logging
import os
import shutil
import sys
import time
from logging.handlers import TimedRotatingFileHandler

# ── Ensure the app directory is on sys.path before any local imports ──────
_APP_DIR = os.path.dirname(os.path.abspath(__file__))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)
os.chdir(_APP_DIR)

import servicemanager
import win32event
import win32service
import win32serviceutil

# ---------------------------------------------------------------------------
# Service identity & runtime settings
# ---------------------------------------------------------------------------

_SVC_NAME         = "EtaApp"
_SVC_DISPLAY_NAME = "e-terraarchive Data Analysis"
_SVC_DESCRIPTION  = (
    "NCC EMS SCADA e-terraarchive historical recording data analysis "
    "web application — Flask served by waitress."
)
_HOST    = os.environ.get("SERVICE_HOST",    "0.0.0.0")
_PORT    = int(os.environ.get("SERVICE_PORT",    "5000"))
_THREADS = int(os.environ.get("SERVICE_THREADS", "8"))


# ---------------------------------------------------------------------------
# Logging (shared by service and CLI helpers)
# ---------------------------------------------------------------------------

def _build_logger() -> logging.Logger:
    log_dir = os.path.join(_APP_DIR, "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "eta_app_service.log")

    fmt = logging.Formatter(
        "%(asctime)s %(levelname)-8s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    fh = TimedRotatingFileHandler(
        log_path, when="midnight", interval=1,
        backupCount=30, encoding="utf-8",
    )
    fh.setFormatter(fmt)

    def _namer(name: str) -> str:
        idx = name.rfind(".log.")
        if idx >= 0:
            return f"{name[:idx]}.{name[idx + 5:]}.log.gz"
        return name + ".gz"

    def _rotator(src: str, dst: str) -> None:
        with open(src, "rb") as fi, gzip.open(dst, "wb") as fo:
            shutil.copyfileobj(fi, fo)
        os.remove(src)

    fh.namer   = _namer
    fh.rotator = _rotator

    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)

    log = logging.getLogger("eta_app_service")
    log.setLevel(logging.INFO)
    log.handlers.clear()
    log.addHandler(fh)
    log.addHandler(ch)
    return log


_log = _build_logger()


# ---------------------------------------------------------------------------
# Windows Service definition
# ---------------------------------------------------------------------------

class EtaAppService(win32serviceutil.ServiceFramework):
    _svc_name_         = _SVC_NAME
    _svc_display_name_ = _SVC_DISPLAY_NAME
    _svc_description_  = _SVC_DESCRIPTION

    def __init__(self, args):
        win32serviceutil.ServiceFramework.__init__(self, args)
        self._stop_event = win32event.CreateEvent(None, 0, 0, None)
        self._server     = None

    # ── Called by SCM when a stop is requested ────────────────────────────
    def SvcStop(self):
        _log.info("Stop signal received — shutting down waitress …")
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        if self._server is not None:
            try:
                self._server.close()
            except Exception:
                pass
        win32event.SetEvent(self._stop_event)

    # ── Called by SCM to run the service ─────────────────────────────────
    def SvcDoRun(self):
        servicemanager.LogMsg(
            servicemanager.EVENTLOG_INFORMATION_TYPE,
            servicemanager.PYS_SERVICE_STARTED,
            (self._svc_name_, ""),
        )
        _log.info(
            "Service started  pid=%d  host=%s  port=%d  threads=%d",
            os.getpid(), _HOST, _PORT, _THREADS,
        )
        try:
            self._run()
        except Exception:
            _log.exception("Unhandled exception — service terminating")
            servicemanager.LogMsg(
                servicemanager.EVENTLOG_ERROR_TYPE,
                servicemanager.PYS_SERVICE_STOPPED,
                (self._svc_name_, " — terminated with error"),
            )

    def _run(self):
        from waitress import create_server
        from eta_app import app as flask_app   # noqa: PLC0415

        _log.info("waitress listening on http://%s:%d", _HOST, _PORT)
        self._server = create_server(flask_app, host=_HOST, port=_PORT, threads=_THREADS)
        self._server.run()
        _log.info("waitress server exited normally.")


# ---------------------------------------------------------------------------
# CLI helpers
# ---------------------------------------------------------------------------

def _sep():
    print("=" * 62)


def _header():
    _sep()
    print(f"  {_SVC_DISPLAY_NAME}")
    print(f"  Service name : {_SVC_NAME}")
    print(f"  Host : {_HOST}   Port : {_PORT}   Threads : {_THREADS}")
    _sep()


_STATUS_MAP = {
    win32service.SERVICE_STOPPED:         "STOPPED",
    win32service.SERVICE_START_PENDING:   "START PENDING",
    win32service.SERVICE_STOP_PENDING:    "STOP PENDING",
    win32service.SERVICE_RUNNING:         "RUNNING",
    win32service.SERVICE_CONTINUE_PENDING:"CONTINUE PENDING",
    win32service.SERVICE_PAUSE_PENDING:   "PAUSE PENDING",
    win32service.SERVICE_PAUSED:          "PAUSED",
}


def _query_status() -> str:
    try:
        code = win32serviceutil.QueryServiceStatus(_SVC_NAME)[1]
        return _STATUS_MAP.get(code, f"UNKNOWN ({code})")
    except Exception as exc:
        return f"NOT INSTALLED  ({exc})"


def cmd_status():
    _header()
    print(f"  Status : {_query_status()}")
    print()


def cmd_debug():
    """Run the app in the foreground (no SCM). Useful for smoke-testing."""
    _header()
    print(f"  Running in FOREGROUND mode — http://localhost:{_PORT}/")
    print("  Press Ctrl+C to stop.")
    _sep()
    try:
        from waitress import serve
        from eta_app import app as flask_app
        serve(flask_app, host=_HOST, port=_PORT, threads=_THREADS)
    except KeyboardInterrupt:
        print("\n[stopped]")


def cmd_install():
    _header()
    try:
        win32serviceutil.HandleCommandLine(EtaAppService)
        print(f"\n  Next steps:")
        print(f"  python eta_app_service.py start")
        print(f"  — or —")
        print(f"  net start {_SVC_NAME}")
    except SystemExit:
        pass    # HandleCommandLine calls sys.exit(0) on success


def cmd_remove():
    _header()
    # Stop the service first if it is running
    status = _query_status()
    if status == "RUNNING":
        print("  Stopping service first …")
        try:
            win32serviceutil.StopService(_SVC_NAME)
            _wait_for_status("STOPPED", timeout=15)
        except Exception as exc:
            print(f"  [WARN] Could not stop service: {exc}")
    try:
        win32serviceutil.RemoveService(_SVC_NAME)
        print(f"  [OK]  Service '{_SVC_NAME}' removed.")
    except Exception as exc:
        print(f"  [ERR] Remove failed: {exc}")
        sys.exit(1)


def cmd_start():
    _header()
    try:
        win32serviceutil.StartService(_SVC_NAME)
        _wait_for_status("RUNNING", timeout=15)
        print(f"  [OK]  Service started.  Status: {_query_status()}")
        print(f"        App : http://localhost:{_PORT}/dataanalysis/")
    except Exception as exc:
        print(f"  [ERR] Start failed: {exc}")
        sys.exit(1)


def cmd_stop():
    _header()
    try:
        win32serviceutil.StopService(_SVC_NAME)
        _wait_for_status("STOPPED", timeout=15)
        print(f"  [OK]  Service stopped.  Status: {_query_status()}")
    except Exception as exc:
        print(f"  [ERR] Stop failed: {exc}")
        sys.exit(1)


def cmd_restart():
    _header()
    print("  Restarting …")
    try:
        win32serviceutil.RestartService(_SVC_NAME)
        _wait_for_status("RUNNING", timeout=20)
        print(f"  [OK]  Service restarted.  Status: {_query_status()}")
        print(f"        App : http://localhost:{_PORT}/dataanalysis/")
    except Exception as exc:
        print(f"  [ERR] Restart failed: {exc}")
        sys.exit(1)


def _wait_for_status(target: str, timeout: int = 15) -> None:
    """Poll until the service reaches *target* status or timeout expires."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _query_status() == target:
            return
        time.sleep(1)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

_CLI = {
    "install":   lambda: win32serviceutil.HandleCommandLine(EtaAppService),
    "remove":    cmd_remove,
    "uninstall": cmd_remove,
    "start":     cmd_start,
    "stop":      cmd_stop,
    "restart":   cmd_restart,
    "status":    cmd_status,
    "debug":     cmd_debug,
}

if __name__ == "__main__":
    if len(sys.argv) == 1:
        # Launched by SCM (no arguments) → hand off to the dispatcher
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(EtaAppService)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        cmd = sys.argv[1].lower()
        if cmd in _CLI:
            _CLI[cmd]()
        else:
            # Unknown command — let pywin32 print its own usage
            win32serviceutil.HandleCommandLine(EtaAppService)
