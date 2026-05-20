#!/Users/jp-home/outpost/api/venv/bin/python3
# Launch: ~/outpost/outpost_toggle.py &
# Requires: /Users/jp-home/outpost/api/venv/bin/python3
# Do NOT launch with system python3 or Homebrew python3
"""
Outpost Toggle — macOS menu bar controller
Sits in the menu bar at login. One click activates
or deactivates the entire outpost stack.
"""
import rumps
import subprocess
import threading
import requests
import time
import os
from pathlib import Path

SUPERVISORD_CONF  = str(Path.home() / "outpost" / "supervisord.conf")
SUPERVISORCTL     = str(Path.home() / "outpost" / "api" / "venv" / "bin" / "supervisorctl")
SUPERVISORD       = str(Path.home() / "outpost" / "api" / "venv" / "bin" / "supervisord")
API_URL           = "http://localhost:8000/health"
REDIS_CLI         = "redis-cli"
DOCKER            = "/opt/homebrew/bin/docker"
COLIMA            = "/opt/homebrew/bin/colima"
CURRENT_USER_FILE = str(Path.home() / "outpost" / "tmp" / "current_user.txt")
DOCKER_HOST       = "unix:///Users/jp-home/.colima/default/docker.sock"

# ── Icons ──
ICON_OFF     = "⬛"
ICON_ON      = "🟢"
ICON_WORKING = "🔄"


def run(cmd: list[str]) -> tuple[int, str]:
    env = os.environ.copy()
    env["DOCKER_HOST"] = DOCKER_HOST
    result = subprocess.run(cmd, capture_output=True, text=True, env=env)
    return result.returncode, result.stdout + result.stderr


def supervisorctl(*args) -> tuple[int, str]:
    return run([SUPERVISORCTL, "-c", SUPERVISORD_CONF] + list(args))


def is_redis_alive() -> bool:
    code, out = run([REDIS_CLI, "ping"])
    return "PONG" in out


def is_api_alive() -> bool:
    try:
        r = requests.get(API_URL, timeout=3)
        return r.status_code == 200
    except Exception:
        return False


def is_outpost_running() -> bool:
    code, out = supervisorctl("status")
    return "RUNNING" in out and out.count("RUNNING") >= 3


def is_colima_running() -> bool:
    code, out = run([COLIMA, "status"])
    return "running" in out.lower()


class OutpostToggle(rumps.App):
    def __init__(self):
        super().__init__(ICON_OFF, quit_button=None)
        self.active = False
        self.transitioning = False

        self.status_item = rumps.MenuItem("Status: Offline")
        self.toggle_item = rumps.MenuItem("Start Outpost", callback=self.toggle)
        self.open_hq     = rumps.MenuItem("Open HQ Dashboard", callback=self.open_dashboard)
        self.check_item  = rumps.MenuItem("Check Status", callback=self.check_status)
        self.quit_item   = rumps.MenuItem("Quit Toggle", callback=self.quit_app)

        self.menu = [
            self.status_item,
            rumps.separator,
            self.toggle_item,
            rumps.separator,
            self.open_hq,
            self.check_item,
            rumps.separator,
            self.quit_item
        ]

        threading.Thread(target=self._initial_check, daemon=True).start()


    def _initial_check(self):
        time.sleep(2)
        if is_outpost_running() and is_api_alive():
            self._set_active(True)
        else:
            self._set_active(False)


    def _set_active(self, active: bool):
        self.active = active
        if active:
            self.title = ICON_ON
            self.status_item.title = "Status: Active"
            self.toggle_item.title = "Stop Outpost"
        else:
            self.title = ICON_OFF
            self.status_item.title = "Status: Offline"
            self.toggle_item.title = "Start Outpost"


    def toggle(self, sender):
        if self.transitioning:
            return
        self.transitioning = True
        self.title = ICON_WORKING
        if self.active:
            threading.Thread(target=self._stop, daemon=True).start()
        else:
            threading.Thread(target=self._start, daemon=True).start()


    def _start(self):
        try:
            # Start Redis
            run(["brew", "services", "start", "redis"])
            time.sleep(2)

            # Ensure Colima is running
            if not is_colima_running():
                run([COLIMA, "start"])
                time.sleep(8)

            # Start supervisord if not running
            code, out = supervisorctl("status")
            if "refused" in out or "no such file" in out.lower():
                run([SUPERVISORD, "-c", SUPERVISORD_CONF])
                time.sleep(3)

            # Start all processes
            supervisorctl("start", "all")
            time.sleep(5)

            if is_api_alive():
                self._set_active(True)
                rumps.notification(
                    "Outpost", "System Active",
                    "All services running. Conductor live.",
                    sound=False
                )
            else:
                self._set_active(False)
                rumps.notification(
                    "Outpost", "Start Failed",
                    "Could not reach API. Check logs.",
                    sound=False
                )
        finally:
            self.transitioning = False


    def _stop(self):
        try:
            rumps.notification(
                "Outpost", "Shutting Down",
                "Stopping all services...",
                sound=False
            )

            # Stop all supervisord processes
            supervisorctl("stop", "all")
            time.sleep(2)

            # Stop and remove Docker container cleanly
            run([DOCKER, "stop", "flask-app"])
            run([DOCKER, "rm",   "flask-app"])

            # Clear current user session so next start is clean
            if os.path.exists(CURRENT_USER_FILE):
                os.remove(CURRENT_USER_FILE)

            # Stop Redis
            run(["brew", "services", "stop", "redis"])

            # Stop Colima
            run([COLIMA, "stop"])

            self._set_active(False)
            rumps.notification(
                "Outpost", "Offline",
                "All services stopped.",
                sound=False
            )
        finally:
            self.transitioning = False


    @rumps.clicked("Open HQ Dashboard")
    def open_dashboard(self, sender):
        venv_python = str(Path.home() / "outpost" / "api" / "venv" / "bin" / "python3")
        wheelhouse  = str(Path.home() / "outpost" / "gui" / "wheelhouse.py")
        subprocess.Popen([venv_python, wheelhouse])


    def check_status(self, sender):
        code, out = supervisorctl("status")
        redis  = "Redis: ALIVE"    if is_redis_alive()    else "Redis: DOWN"
        api    = "API: ALIVE"      if is_api_alive()      else "API: DOWN"
        colima = "Colima: RUNNING" if is_colima_running() else "Colima: STOPPED"
        rumps.alert(
            title="Outpost Status",
            message=f"{redis}\n{api}\n{colima}\n\n{out[:400]}"
        )


    def quit_app(self, sender):
        if self.active:
            if rumps.alert(
                title="Quit Toggle",
                message="Outpost is still running. Stop it before quitting?",
                ok="Stop & Quit",
                cancel="Just Quit"
            ) == 1:
                self._stop()
        rumps.quit_application()


if __name__ == "__main__":
    OutpostToggle().run()