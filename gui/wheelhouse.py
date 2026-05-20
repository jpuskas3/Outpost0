import sys
import os
import sqlite3
import subprocess
import threading
import json
import requests
import websocket
from datetime import datetime
from pathlib import Path
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QDialog, QLineEdit, QMessageBox, QComboBox,
    QFrame, QStackedWidget, QFileSystemModel, QTreeView,
    QTextEdit, QScrollArea, QSizePolicy, QGridLayout
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QObject
from PyQt5.QtGui import QFont

# -------------------- Paths --------------------
BASE_DIR          = os.path.expanduser("~/outpost")
CURRENT_USER_FILE = os.path.join(BASE_DIR, "tmp", "current_user.txt")
USER_DB_PATH      = os.path.join(BASE_DIR, "4instance", "users.db")
INSTANCE_DIR      = os.path.join(BASE_DIR, "instance")
DATA_DIR          = os.path.join(BASE_DIR, "data")
SUPERVISORCTL     = str(Path.home() / "outpost" / "api" / "venv" / "bin" / "supervisorctl")
SUPERVISORD_CONF  = str(Path.home() / "outpost" / "supervisord.conf")
DOCKER_SOCK       = "unix:///Users/jp-home/.colima/default/docker.sock"

OUTPOST_API       = "http://localhost:8000"
WS_URL            = "ws://localhost:8000/ws"

# -------------------- Helpers --------------------
def read_current_user():
    try:
        with open(CURRENT_USER_FILE, "r") as f:
            return f.read().strip()
    except IOError:
        return None

def clear_current_user():
    try:
        os.remove(CURRENT_USER_FILE)
    except OSError:
        pass

def is_api_alive():
    try:
        r = requests.get(f"{OUTPOST_API}/health", timeout=2)
        return r.status_code == 200
    except Exception:
        return False

def is_redis_alive():
    try:
        result = subprocess.run(["redis-cli", "ping"], capture_output=True, text=True, timeout=2)
        return "PONG" in result.stdout
    except Exception:
        return False

def is_container_running():
    try:
        env = os.environ.copy()
        env["DOCKER_HOST"] = DOCKER_SOCK
        result = subprocess.run(
            ["/opt/homebrew/bin/docker", "ps", "--filter", "name=flask-app", "--format", "{{.Names}}"],
            capture_output=True, text=True, timeout=3, env=env
        )
        return "flask-app" in result.stdout
    except Exception:
        return False

def is_compiler_alive():
    try:
        r = requests.get(f"{OUTPOST_API}/api/v1/compiler/status", timeout=2)
        if r.ok:
            return r.json().get("live", False)
        return False
    except Exception:
        return False

def get_supervisord_status():
    try:
        result = subprocess.run(
            [SUPERVISORCTL, "-c", SUPERVISORD_CONF, "status"],
            capture_output=True, text=True, timeout=5
        )
        return result.stdout
    except Exception:
        return ""

def get_docker_containers():
    try:
        env = os.environ.copy()
        env["DOCKER_HOST"] = DOCKER_SOCK
        result = subprocess.run(
            ["/opt/homebrew/bin/docker", "ps", "-a", "--format", "{{.Names}}\t{{.Status}}\t{{.Ports}}"],
            capture_output=True, text=True, timeout=3, env=env
        )
        containers = []
        for line in result.stdout.strip().split("\n"):
            if line:
                parts = line.split("\t")
                containers.append({
                    "name":   parts[0] if len(parts) > 0 else "",
                    "status": parts[1] if len(parts) > 1 else "",
                    "ports":  parts[2] if len(parts) > 2 else ""
                })
        return containers
    except Exception:
        return []

# -------------------- WebSocket Worker --------------------
class WSWorker(QObject):
    message_received = pyqtSignal(dict)
    connected        = pyqtSignal()
    disconnected     = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._ws      = None
        self._running = False

    def start(self):
        self._running = True
        t = threading.Thread(target=self._run, daemon=True)
        t.start()

    def stop(self):
        self._running = False
        if self._ws:
            self._ws.close()

    def send(self, data: dict):
        if self._ws:
            try:
                self._ws.send(json.dumps(data))
            except Exception:
                pass

    def _run(self):
        while self._running:
            try:
                self._ws = websocket.WebSocketApp(
                    WS_URL,
                    on_open=lambda ws: self.connected.emit(),
                    on_message=lambda ws, msg: self._on_message(msg),
                    on_close=lambda ws, c, m: self.disconnected.emit(),
                    on_error=lambda ws, e: None
                )
                self._ws.run_forever()
            except Exception:
                pass
            if self._running:
                import time
                time.sleep(5)

    def _on_message(self, msg):
        try:
            data = json.loads(msg)
            self.message_received.emit(data)
        except Exception:
            pass

# -------------------- Styles --------------------
MAIN_STYLE = """
QWidget {
    background-color: #1a1a1a;
    color: #f0f0f0;
    font-family: -apple-system, 'Helvetica Neue', Arial, sans-serif;
    font-size: 13px;
}
QPushButton {
    background-color: #2d2d2d;
    color: #f0f0f0;
    border: 1px solid #444444;
    border-radius: 5px;
    padding: 5px 12px;
}
QPushButton:hover {
    background-color: #3a3a3a;
    border-color: #009578;
}
QPushButton:pressed {
    background-color: #009578;
}
QComboBox {
    background-color: #2d2d2d;
    border: 1px solid #444444;
    border-radius: 4px;
    padding: 4px 8px;
    color: #f0f0f0;
}
QLineEdit, QTextEdit {
    background-color: #2d2d2d;
    border: 1px solid #444444;
    border-radius: 4px;
    padding: 6px 10px;
    color: #f0f0f0;
}
QScrollBar:vertical {
    background: #1a1a1a;
    width: 6px;
}
QScrollBar::handle:vertical {
    background: #444;
    border-radius: 3px;
}
"""

FACE_BTN_STYLE = """
QPushButton {
    background-color: #2a2a2a;
    color: #cccccc;
    border: 1px solid #3a3a3a;
    border-radius: 5px;
    padding: 6px 16px;
    font-size: 13px;
}
QPushButton:hover { background-color: #333333; color: #ffffff; }
"""

FACE_BTN_ACTIVE = """
QPushButton {
    background-color: #009578;
    color: #ffffff;
    border: 1px solid #009578;
    border-radius: 5px;
    padding: 6px 16px;
    font-size: 13px;
}
"""

# -------------------- Status Dot --------------------
class StatusDot(QLabel):
    def __init__(self, label, parent=None):
        super().__init__(parent)
        self.label_text = label
        self.setFixedHeight(24)
        self.set_status(False)

    def set_status(self, alive):
        color = "#00c47a" if alive else "#ff4d4d"
        self.setText(f"●  {self.label_text}")
        self.setStyleSheet(f"color: {color}; font-size: 12px;")

# -------------------- ChangePasswordDialog --------------------
class ChangePasswordDialog(QDialog):
    def __init__(self, username, parent=None):
        super().__init__(parent)
        self.username = username
        self.setWindowTitle("Change Password")
        self.setFixedSize(320, 160)
        self.setStyleSheet(MAIN_STYLE)
        layout = QVBoxLayout()
        layout.setSpacing(10)
        self.pass_input = QLineEdit()
        self.pass_input.setEchoMode(QLineEdit.Password)
        self.pass_input.setPlaceholderText("New password")
        self.confirm_input = QLineEdit()
        self.confirm_input.setEchoMode(QLineEdit.Password)
        self.confirm_input.setPlaceholderText("Confirm password")
        self.submit_btn = QPushButton("Update Password")
        self.submit_btn.clicked.connect(self.change_password)
        layout.addWidget(self.pass_input)
        layout.addWidget(self.confirm_input)
        layout.addWidget(self.submit_btn)
        self.setLayout(layout)

    def change_password(self):
        new_pw  = self.pass_input.text().strip()
        confirm = self.confirm_input.text().strip()
        if not new_pw or not confirm:
            QMessageBox.warning(self, "Error", "Please fill in both fields.")
            return
        if new_pw != confirm:
            QMessageBox.warning(self, "Error", "Passwords do not match.")
            return
        try:
            with sqlite3.connect(USER_DB_PATH) as conn:
                c = conn.cursor()
                c.execute("UPDATE users SET password=? WHERE username=?", (new_pw, self.username))
                if c.rowcount == 0:
                    QMessageBox.warning(self, "Error", f"User '{self.username}' not found.")
                    return
                conn.commit()
            for db_path in [
                os.path.join(INSTANCE_DIR, f"{self.username}.db"),
                os.path.join(INSTANCE_DIR, "user.db")
            ]:
                if os.path.exists(db_path):
                    with sqlite3.connect(db_path) as conn:
                        c = conn.cursor()
                        c.execute("UPDATE users SET password=? WHERE username=?", (new_pw, self.username))
                        conn.commit()
            QMessageBox.information(self, "Success", "Password updated.")
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

# -------------------- Face: Home --------------------
class HomeFace(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout()
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(16)
        layout.setAlignment(Qt.AlignTop)

        title = QLabel("Home Dashboard")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #f0f0f0;")
        layout.addWidget(title)

        rt_label = QLabel("Real-Time Events")
        rt_label.setStyleSheet("font-size: 11px; color: #aaaaaa; text-transform: uppercase; letter-spacing: 1px;")
        layout.addWidget(rt_label)

        self.realtime_box = QTextEdit()
        self.realtime_box.setReadOnly(True)
        self.realtime_box.setFixedHeight(120)
        self.realtime_box.setStyleSheet("background: #111; border: 1px solid #333; color: #00c47a; font-family: monospace; font-size: 11px;")
        self.realtime_box.setPlaceholderText("Live system events will appear here...")
        layout.addWidget(self.realtime_box)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color: #333;")
        layout.addWidget(line)

        svc_label = QLabel("Automated Services")
        svc_label.setStyleSheet("font-size: 11px; color: #aaaaaa; text-transform: uppercase; letter-spacing: 1px;")
        layout.addWidget(svc_label)

        self.services_grid = QWidget()
        self.services_layout = QGridLayout(self.services_grid)
        self.services_layout.setSpacing(8)

        services = [
            ("Contemplation Engine", "#534AB7"),
            ("Execution Engine",     "#009578"),
            ("Task Engine",          "#009578"),
            ("Virtue Gate",          "#BA7517"),
            ("Serial Listener",      "#009578"),
            ("ROG Wake",             "#534AB7"),
        ]
        for i, (name, color) in enumerate(services):
            btn = QPushButton(name)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: rgba(255,255,255,0.03);
                    border: 1px solid {color};
                    border-radius: 6px;
                    color: {color};
                    padding: 8px;
                    font-size: 11px;
                }}
                QPushButton:hover {{ background: rgba(255,255,255,0.07); }}
            """)
            self.services_layout.addWidget(btn, i // 2, i % 2)
        layout.addWidget(self.services_grid)

        line2 = QFrame()
        line2.setFrameShape(QFrame.HLine)
        line2.setStyleSheet("color: #333;")
        layout.addWidget(line2)

        proj_label = QLabel("Projects")
        proj_label.setStyleSheet("font-size: 11px; color: #aaaaaa; text-transform: uppercase; letter-spacing: 1px;")
        layout.addWidget(proj_label)

        self.workshop_btn = QPushButton("⚙  Open Projects Workshop")
        self.workshop_btn.setStyleSheet("""
            QPushButton {
                background: #2a2a2a;
                border: 1px solid #555;
                border-radius: 6px;
                color: #f0f0f0;
                padding: 10px;
                font-size: 13px;
                text-align: left;
            }
            QPushButton:hover { border-color: #009578; color: #009578; }
        """)
        layout.addWidget(self.workshop_btn)
        layout.addStretch()
        self.setLayout(layout)

    def add_realtime_event(self, text):
        ts = datetime.now().strftime("%H:%M:%S")
        self.realtime_box.append(f"[{ts}] {text}")

# -------------------- Face: Profile --------------------
class ProfileFace(QWidget):
    def __init__(self, username, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout()
        layout.setAlignment(Qt.AlignTop)
        layout.setSpacing(14)
        layout.setContentsMargins(20, 20, 20, 20)

        title = QLabel("Profile & System")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #f0f0f0;")
        layout.addWidget(title)

        user_label = QLabel(f"Active User:  {username}")
        user_label.setStyleSheet("font-size: 14px; color: #aaaaaa;")
        layout.addWidget(user_label)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color: #333333;")
        layout.addWidget(line)

        status_title = QLabel("Service Health")
        status_title.setStyleSheet("font-size: 11px; color: #777777; text-transform: uppercase; letter-spacing: 1px;")
        layout.addWidget(status_title)

        self.dot_api       = StatusDot("Outpost API")
        self.dot_redis     = StatusDot("Redis")
        self.dot_flask     = StatusDot("Flask Container")
        self.dot_conductor = StatusDot("Conductor (Arduino)")
        self.dot_compiler  = StatusDot("Compiler (ROG)")

        for dot in [self.dot_api, self.dot_redis, self.dot_flask, self.dot_conductor, self.dot_compiler]:
            layout.addWidget(dot)

        refresh_btn = QPushButton("Refresh Status")
        refresh_btn.setFixedWidth(140)
        refresh_btn.clicked.connect(self.refresh)
        layout.addWidget(refresh_btn)
        layout.addStretch()
        self.setLayout(layout)
        self.refresh()

    def refresh(self):
        self.dot_api.set_status(is_api_alive())
        self.dot_redis.set_status(is_redis_alive())
        self.dot_flask.set_status(is_container_running())
        self.dot_compiler.set_status(is_compiler_alive())

    def set_conductor(self, alive):
        self.dot_conductor.set_status(alive)

# -------------------- Face: Library --------------------
class LibraryFace(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout()
        layout.setContentsMargins(20, 20, 20, 20)
        title = QLabel("Library — Data Directory")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #f0f0f0;")
        layout.addWidget(title)
        self.model = QFileSystemModel()
        self.model.setRootPath(DATA_DIR)
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setRootIndex(self.model.index(DATA_DIR))
        self.tree.setStyleSheet("background: #1e1e1e; color: #cccccc; border: none;")
        self.tree.hideColumn(1)
        self.tree.hideColumn(2)
        self.tree.hideColumn(3)
        layout.addWidget(self.tree)
        self.setLayout(layout)

# -------------------- Face: Labs --------------------
class LabsFace(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout()
        layout.setAlignment(Qt.AlignTop)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)
        title = QLabel("Labs — Container Management")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #f0f0f0;")
        layout.addWidget(title)
        self.status_label = QLabel("Status: Ready")
        self.status_label.setStyleSheet("color: #aaaaaa; font-size: 12px;")
        layout.addWidget(self.status_label)
        self.container_selector = QComboBox()
        layout.addWidget(self.container_selector)
        btn_row = QHBoxLayout()
        self.start_btn = QPushButton("Start")
        self.stop_btn  = QPushButton("Stop")
        self.logs_btn  = QPushButton("Logs")
        self.start_btn.clicked.connect(self.start_container)
        self.stop_btn.clicked.connect(self.stop_container)
        self.logs_btn.clicked.connect(self.show_logs)
        for btn in [self.start_btn, self.stop_btn, self.logs_btn]:
            btn_row.addWidget(btn)
        layout.addLayout(btn_row)
        refresh_btn = QPushButton("Refresh List")
        refresh_btn.setFixedWidth(140)
        refresh_btn.clicked.connect(self.refresh_containers)
        layout.addWidget(refresh_btn)
        layout.addStretch()
        self.setLayout(layout)
        self.refresh_containers()

    def refresh_containers(self):
        self.container_selector.clear()
        containers = get_docker_containers()
        if not containers:
            self.container_selector.addItem("No containers found")
            return
        for c in containers:
            label = f"{c['name']}  [{c['status']}]"
            if c["ports"]:
                label += f"  {c['ports']}"
            self.container_selector.addItem(label, userData=c["name"])

    def _selected_name(self):
        return self.container_selector.itemData(self.container_selector.currentIndex())

    def _docker_env(self):
        env = os.environ.copy()
        env["DOCKER_HOST"] = DOCKER_SOCK
        return env

    def start_container(self):
        name = self._selected_name()
        if not name:
            return
        try:
            subprocess.Popen(["/opt/homebrew/bin/docker", "start", name], env=self._docker_env())
            self.status_label.setText(f"Starting {name}...")
        except Exception as e:
            self.status_label.setText(f"Error: {e}")

    def stop_container(self):
        name = self._selected_name()
        if not name:
            return
        try:
            subprocess.run(["/opt/homebrew/bin/docker", "stop", name], timeout=15, env=self._docker_env())
            self.status_label.setText(f"Stopped {name}.")
            self.refresh_containers()
        except Exception as e:
            self.status_label.setText(f"Error: {e}")

    def show_logs(self):
        name = self._selected_name()
        if not name:
            return
        try:
            result = subprocess.run(
                ["/opt/homebrew/bin/docker", "logs", "--tail", "50", name],
                capture_output=True, text=True, timeout=5, env=self._docker_env()
            )
            msg = QMessageBox(self)
            msg.setWindowTitle(f"Logs — {name}")
            msg.setText((result.stdout + result.stderr)[:3000] or "No logs.")
            msg.exec_()
        except Exception as e:
            self.status_label.setText(f"Error: {e}")

# -------------------- Face: Network --------------------
class NetworkFace(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout()
        layout.setAlignment(Qt.AlignTop)
        layout.setSpacing(14)
        layout.setContentsMargins(20, 20, 20, 20)
        title = QLabel("Network — Service Status")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #f0f0f0;")
        layout.addWidget(title)
        self.dot_api      = StatusDot("Outpost API")
        self.dot_redis    = StatusDot("Redis")
        self.dot_flask    = StatusDot("Flask Container")
        self.dot_samsung  = StatusDot("Samsung Gateway")
        self.dot_compiler = StatusDot("Compiler (ROG)")
        for dot in [self.dot_api, self.dot_redis, self.dot_flask, self.dot_samsung, self.dot_compiler]:
            layout.addWidget(dot)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setFixedWidth(100)
        refresh_btn.clicked.connect(self.refresh)
        layout.addWidget(refresh_btn)
        layout.addStretch()
        self.setLayout(layout)
        self.refresh()

    def refresh(self):
        self.dot_api.set_status(is_api_alive())
        self.dot_redis.set_status(is_redis_alive())
        self.dot_flask.set_status(is_container_running())
        self.dot_compiler.set_status(is_compiler_alive())
        self.dot_samsung.set_status(self._ping_samsung())

    def _ping_samsung(self):
        try:
            result = subprocess.run(
                ["ping", "-c", "1", "-W", "1", "192.168.0.105"],
                capture_output=True, timeout=3
            )
            return result.returncode == 0
        except Exception:
            return False

# -------------------- Face: AI Assist --------------------
class AIAssistFace(QWidget):
    directive_sent = pyqtSignal(dict)
    clarify_sent   = pyqtSignal(dict)
    abort_sent     = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.active_directive_id = None
        self.directive_locked    = False
        self.ai_question         = None
        self.responding          = False
        self.response_text       = ""

        layout = QVBoxLayout()
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        # Header
        header = QHBoxLayout()
        title = QLabel("AI Assist")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #f0f0f0;")
        header.addWidget(title)
        header.addStretch()
        self.conn_dot = QLabel("● disconnected")
        self.conn_dot.setStyleSheet("color: #ff4d4d; font-size: 11px;")
        header.addWidget(self.conn_dot)
        layout.addLayout(header)

        # Stats row
        stats_row = QHBoxLayout()
        self.stat_queued    = self._make_stat("0", "queued")
        self.stat_thinking  = self._make_stat("0", "thinking")
        self.stat_resolved  = self._make_stat("0", "resolved")
        self.stat_notpassed = self._make_stat("0", "not passed")
        for s in [self.stat_queued, self.stat_thinking, self.stat_resolved, self.stat_notpassed]:
            stats_row.addWidget(s)
        stats_row.addStretch()
        layout.addLayout(stats_row)

        # Four box grid
        grid = QGridLayout()
        grid.setSpacing(8)

        # Directive box
        dir_box = self._make_box("Directive")
        dir_inner = QVBoxLayout()
        self.utterance_input = QTextEdit()
        self.utterance_input.setPlaceholderText("Tell your outpost what to do...")
        self.utterance_input.setFixedHeight(80)
        dir_inner.addWidget(self.utterance_input)
        urgency_row = QHBoxLayout()
        self.urgency_combo = QComboBox()
        self.urgency_combo.addItems(["low", "medium", "high", "critical"])
        self.urgency_combo.setCurrentText("medium")
        self.domain_combo = QComboBox()
        self.domain_combo.addItems(["personal", "business", "homelab"])
        self.domain_combo.setCurrentText("homelab")
        urgency_row.addWidget(self.urgency_combo)
        urgency_row.addWidget(self.domain_combo)
        dir_inner.addLayout(urgency_row)
        send_row = QHBoxLayout()
        self.send_btn = QPushButton("Send")
        self.send_btn.setStyleSheet("background: #009578; color: white; border: none; border-radius: 5px; padding: 6px;")
        self.send_btn.clicked.connect(self.handle_send)
        self.abort_btn = QPushButton("⊘")
        self.abort_btn.setStyleSheet("background: rgba(226,75,74,0.2); border: 1px solid #E24B4A; color: #E24B4A; border-radius: 5px; padding: 6px;")
        self.abort_btn.clicked.connect(self.handle_abort)
        self.abort_btn.setVisible(False)
        send_row.addWidget(self.send_btn)
        send_row.addWidget(self.abort_btn)
        dir_inner.addLayout(send_row)
        dir_box.layout().addLayout(dir_inner)
        grid.addWidget(dir_box, 0, 0)

        # Clarify box
        clar_box = self._make_box("Clarify")
        clar_inner = QVBoxLayout()
        self.clarify_input = QTextEdit()
        self.clarify_input.setPlaceholderText("Inject context or answer AI question...")
        self.clarify_input.setFixedHeight(80)
        clar_inner.addWidget(self.clarify_input)
        self.clarify_btn = QPushButton("Inject")
        self.clarify_btn.setStyleSheet("background: rgba(83,74,183,0.2); border: 1px solid #534AB7; color: #534AB7; border-radius: 5px; padding: 6px;")
        self.clarify_btn.clicked.connect(self.handle_clarify)
        clar_inner.addWidget(self.clarify_btn)
        clar_box.layout().addLayout(clar_inner)
        grid.addWidget(clar_box, 0, 1)

        # Reasoning box
        reason_box = self._make_box("Reasoning")
        reason_inner = QVBoxLayout()
        self.reasoning_feed = QTextEdit()
        self.reasoning_feed.setReadOnly(True)
        self.reasoning_feed.setFixedHeight(120)
        self.reasoning_feed.setStyleSheet("background: #111; border: 1px solid #333; color: #888; font-family: monospace; font-size: 11px;")
        reason_inner.addWidget(self.reasoning_feed)
        reason_box.layout().addLayout(reason_inner)
        grid.addWidget(reason_box, 1, 0)

        # Response box
        response_box = self._make_box("Response")
        response_inner = QVBoxLayout()
        self.response_feed = QTextEdit()
        self.response_feed.setReadOnly(True)
        self.response_feed.setFixedHeight(120)
        self.response_feed.setStyleSheet("background: #111; border: 1px solid #333; color: #cccccc; font-size: 12px;")
        response_inner.addWidget(self.response_feed)
        response_box.layout().addLayout(response_inner)
        grid.addWidget(response_box, 1, 1)

        layout.addLayout(grid)

        # Recent resolutions
        res_label = QLabel("Recent Resolutions")
        res_label.setStyleSheet("font-size: 11px; color: #aaaaaa; text-transform: uppercase; letter-spacing: 1px; margin-top: 8px;")
        layout.addWidget(res_label)
        self.resolutions_feed = QTextEdit()
        self.resolutions_feed.setReadOnly(True)
        self.resolutions_feed.setFixedHeight(80)
        self.resolutions_feed.setStyleSheet("background: #111; border: 1px solid #333; color: #888; font-size: 11px;")
        self.resolutions_feed.setPlaceholderText("Resolutions will appear here...")
        layout.addWidget(self.resolutions_feed)

        # Service strip
        svc_row = QHBoxLayout()
        self.svc_dots = {}
        for svc_id, label, icon in [
            ("execution_engine",     "exec",        "◎"),
            ("contemplation_engine", "contemplate", "◈"),
            ("serial_listener",      "arduino",     "⬡"),
            ("rog_wake",             "compiler",    "▣"),
            ("virtue_gate",          "virtue",      "⚖"),
            ("task_engine",          "tasks",       "▶"),
            ("outpost_api",          "api",         "◉"),
        ]:
            dot = QLabel(f"{icon} {label}")
            dot.setStyleSheet("color: #444; font-size: 11px; padding: 2px 6px;")
            dot.setToolTip(svc_id)
            self.svc_dots[svc_id] = dot
            svc_row.addWidget(dot)
        svc_row.addStretch()
        layout.addLayout(svc_row)

        layout.addStretch()
        self.setLayout(layout)

    def _make_box(self, title):
        box = QWidget()
        box.setStyleSheet("background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px;")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 8, 10, 8)
        lbl = QLabel(title.upper())
        lbl.setStyleSheet("font-size: 10px; color: #aaaaaa; letter-spacing: 1px;")
        layout.addWidget(lbl)
        return box

    def _make_stat(self, val, label):
        w = QWidget()
        w.setStyleSheet("background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.06); border-radius: 6px;")
        l = QVBoxLayout(w)
        l.setContentsMargins(8, 6, 8, 6)
        v = QLabel(val)
        v.setStyleSheet("font-size: 18px; font-weight: bold; color: #f0f0f0;")
        v.setAlignment(Qt.AlignCenter)
        lbl = QLabel(label)
        lbl.setStyleSheet("font-size: 9px; color: #aaaaaa;")
        lbl.setAlignment(Qt.AlignCenter)
        l.addWidget(v)
        l.addWidget(lbl)
        w.val_label = v
        return w

    def add_reasoning(self, text):
        ts = datetime.now().strftime("%H:%M:%S")
        self.reasoning_feed.append(f"[{ts}] {text}")

    def set_connected(self, connected):
        if connected:
            self.conn_dot.setText("● connected")
            self.conn_dot.setStyleSheet("color: #00c47a; font-size: 11px;")
            self.set_svc_dot("outpost_api", True)
        else:
            self.conn_dot.setText("● disconnected")
            self.conn_dot.setStyleSheet("color: #ff4d4d; font-size: 11px;")
            self.set_svc_dot("outpost_api", False)

    def set_arduino(self, alive):
        self.set_svc_dot("serial_listener", alive)

    def set_compiler(self, alive):
        color = "#534AB7" if alive else "#444"
        dot = self.svc_dots.get("rog_wake")
        if dot:
            dot.setStyleSheet(f"color: {color}; font-size: 11px; padding: 2px 6px;")

    def set_svc_dot(self, svc_id, alive):
        dot = self.svc_dots.get(svc_id)
        if dot:
            color = "#009578" if alive else "#444"
            dot.setStyleSheet(f"color: {color}; font-size: 11px; padding: 2px 6px;")

    def update_from_supervisord(self, status_output):
        for svc_id in self.svc_dots:
            if svc_id == "outpost_api":
                continue
            if svc_id in status_output:
                after = status_output.split(svc_id)[1][:30]
                alive = "RUNNING" in after
                self.set_svc_dot(svc_id, alive)

    def handle_send(self):
        text = self.utterance_input.toPlainText().strip()
        if not text:
            return
        self.directive_sent.emit({
            "user_utterance": text,
            "source": "wheelhouse",
            "urgency": self.urgency_combo.currentText(),
            "domain": self.domain_combo.currentText(),
            "virtue_tags": ["precision", "accountability"],
            "deadline": None
        })
        self.utterance_input.clear()
        self.abort_btn.setVisible(True)
        self.directive_locked = True
        self.add_reasoning(f'— Directive: "{text[:60]}"')

    def handle_clarify(self):
        text = self.clarify_input.toPlainText().strip()
        if not text or not self.active_directive_id:
            return
        self.clarify_sent.emit({
            "directive_id": self.active_directive_id,
            "clarification": text,
            "answering_question": bool(self.ai_question)
        })
        self.clarify_input.clear()
        self.ai_question = None

    def handle_abort(self):
        if self.active_directive_id:
            self.abort_sent.emit(self.active_directive_id)
            self.add_reasoning("⊘ Abort requested")

    def process_ws_message(self, data):
        event = data.get("event", "")
        dtype = data.get("type", "")

        if dtype == "system_snapshot":
            queues = data.get("queues", {})
            if "contemplation" in queues:
                self.stat_thinking.val_label.setText(str(queues["contemplation"]))
            ledger = data.get("ledger", {})
            if "recent_resolutions" in ledger:
                self._update_resolutions(ledger["recent_resolutions"])
            if data.get("arduino_connected") is not None:
                self.set_arduino(data["arduino_connected"])
            return

        if event == "clarification_needed":
            self.ai_question = data.get("question", "")
            self.add_reasoning(f'? AI question: "{self.ai_question}"')
            self.clarify_btn.setText("Send Answer")
            self.clarify_btn.setStyleSheet("background: rgba(0,197,122,0.2); border: 1px solid #00c47a; color: #00c47a; border-radius: 5px; padding: 6px;")
            return

        if event == "clarification_received":
            self.ai_question = None
            self.clarify_btn.setText("Inject")
            self.clarify_btn.setStyleSheet("background: rgba(83,74,183,0.2); border: 1px solid #534AB7; color: #534AB7; border-radius: 5px; padding: 6px;")
            self.add_reasoning("✓ Clarification received")
            return

        if event == "task_aborted":
            self.directive_locked = False
            self.active_directive_id = None
            self.ai_question = None
            self.abort_btn.setVisible(False)
            self.add_reasoning(f"⊘ Aborted — {data.get('reason', '')}")
            return

        if event == "task_resolved":
            self.directive_locked = False
            self.active_directive_id = None
            self.abort_btn.setVisible(False)
            self.add_reasoning(f"✓ Resolved — {data.get('outcome', '')}")
            return

        if event == "task_executing":
            self.active_directive_id = data.get("directive_id")
            self.directive_locked = True
            self.add_reasoning(f"▶ Task started — {str(data.get('directive_id', ''))[:8]}")
            self.set_svc_dot("execution_engine", True)
            return

        if event == "rehearsal_complete":
            self.add_reasoning(f"◈ Rehearsal complete — {data.get('spine_anchors', 0)} anchors — AI is warm")
            return

        if event == "reasoning_step":
            self.add_reasoning(data.get("message", ""))
            return

        if event == "response_token":
            self.responding = True
            self.response_text += data.get("token", "")
            self.response_feed.setPlainText(self.response_text)
            return

        if event == "response_complete":
            self.responding = False
            self.response_text = data.get("full_response", self.response_text)
            self.response_feed.setPlainText(self.response_text)
            self.add_reasoning(f"◎ Response complete — {len(data.get('sources', []))} sources")
            return

        if event == "filter_checked":
            passed = "✓ passed" if data.get("passed") else "✗ failed"
            self.add_reasoning(f"⬡ Filter — {passed}")
            return

        if event == "virtue_audit_complete":
            dec = "✓ passed" if data.get("decision") == "passed" else "noted"
            self.add_reasoning(f"⚖ Virtue — {dec}")
            self.set_svc_dot("virtue_gate", True)
            return

        if event == "searching":
            self.add_reasoning(f"⌕ Searching: {data.get('query', '')}")
            return

        if event == "traversal_started":
            self.add_reasoning(f"◈ Memory — {data.get('direction', '')}")
            self.set_svc_dot("contemplation_engine", True)
            return

    def _update_resolutions(self, resolutions):
        lines = []
        for r in resolutions[:5]:
            outcome = r.get("outcome", "")
            utt = (r.get("directive_raw") or r.get("user_utterance") or "")[:50]
            ts = r.get("resolved_at", "")[:19]
            lines.append(f"[{outcome}] {utt}  {ts}")
        self.resolutions_feed.setPlainText("\n".join(lines))

# -------------------- Face: Placeholder --------------------
class PlaceholderFace(QWidget):
    def __init__(self, label, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout()
        layout.setAlignment(Qt.AlignCenter)
        lbl = QLabel(label)
        lbl.setStyleSheet("font-size: 22px; color: #444444;")
        lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(lbl)
        self.setLayout(layout)

# -------------------- MainWindow --------------------
class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.username = read_current_user()
        if not self.username:
            QMessageBox.warning(self, "Not Logged In", "No active session. Please log in first.")
            sys.exit(1)

        self.ws_worker = WSWorker()
        self.ws_worker.message_received.connect(self.on_ws_message)
        self.ws_worker.connected.connect(self.on_ws_connected)
        self.ws_worker.disconnected.connect(self.on_ws_disconnected)
        self.ws_worker.start()

        self.initUI()

        self.refresh_timer = QTimer()
        self.refresh_timer.timeout.connect(self.auto_refresh)
        self.refresh_timer.start(30000)

        self.svc_timer = QTimer()
        self.svc_timer.timeout.connect(self._refresh_service_strip)
        self.svc_timer.start(10000)

        QTimer.singleShot(2000, self._refresh_service_strip)

    def initUI(self):
        self.setWindowTitle("Outpost HQ — Wheelhouse")
        self.setMinimumSize(1000, 700)
        self.setStyleSheet(MAIN_STYLE)

        root = QVBoxLayout()
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Face selector bar
        face_bar = QWidget()
        face_bar.setStyleSheet("background-color: #111111; border-bottom: 1px solid #2a2a2a;")
        face_bar_layout = QHBoxLayout(face_bar)
        face_bar_layout.setContentsMargins(12, 6, 12, 6)
        face_bar_layout.setSpacing(6)

        self.face_buttons = []
        face_labels = ["Home", "Profile", "Library", "Labs", "Network", "Media", "Maps", "AI Assist"]
        for i, label in enumerate(face_labels):
            btn = QPushButton(label)
            btn.setStyleSheet(FACE_BTN_STYLE)
            btn.clicked.connect(lambda checked, idx=i: self.switch_face(idx))
            face_bar_layout.addWidget(btn)
            self.face_buttons.append(btn)
        face_bar_layout.addStretch()
        root.addWidget(face_bar)

        # Content stack
        self.stack = QStackedWidget()

        self.home_face    = HomeFace()
        self.profile_face = ProfileFace(self.username)
        self.library_face = LibraryFace()
        self.labs_face    = LabsFace()
        self.network_face = NetworkFace()
        self.media_face   = PlaceholderFace("Media — Coming Soon")
        self.maps_face    = PlaceholderFace("Maps — Coming Soon")
        self.ai_face      = AIAssistFace()

        self.ai_face.directive_sent.connect(self.send_directive)
        self.ai_face.clarify_sent.connect(self.send_clarify)
        self.ai_face.abort_sent.connect(self.send_abort)

        for face in [self.home_face, self.profile_face, self.library_face,
                     self.labs_face, self.network_face, self.media_face,
                     self.maps_face, self.ai_face]:
            self.stack.addWidget(face)

        root.addWidget(self.stack, stretch=1)

        # Bottom toolbar
        toolbar = QWidget()
        toolbar.setFixedHeight(52)
        toolbar.setStyleSheet("background-color: #0d0d0d; border-top: 1px solid #2a2a2a;")
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(16, 0, 16, 0)
        tb.setSpacing(8)

        user_label = QLabel(f"  {self.username}")
        user_label.setStyleSheet("color: #009578; font-weight: bold; font-size: 13px;")
        tb.addWidget(user_label)

        for label, slot in [
            ("Log Out",         self.logout),
            ("Delete User",     self.delete_user),
            ("Change Password", self.change_password),
            ("Update Key",      self.update_key)
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(slot)
            tb.addWidget(btn)

        tb.addStretch()

        for label, slot in [
            ("Open",     self.showMaximized),
            ("Minimize", self.showMinimized),
            ("Close",    self.close)
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(slot)
            tb.addWidget(btn)

        root.addWidget(toolbar)
        self.setLayout(root)
        self.switch_face(0)

    def switch_face(self, idx):
        self.stack.setCurrentIndex(idx)
        for i, btn in enumerate(self.face_buttons):
            btn.setStyleSheet(FACE_BTN_ACTIVE if i == idx else FACE_BTN_STYLE)

    def auto_refresh(self):
        self.profile_face.refresh()
        self.network_face.refresh()
        self.ai_face.set_compiler(is_compiler_alive())

    def _refresh_service_strip(self):
        status_output = get_supervisord_status()
        if status_output:
            self.ai_face.update_from_supervisord(status_output)
        self.ai_face.set_svc_dot("outpost_api", is_api_alive())

    # ── WebSocket handlers ──
    def on_ws_connected(self):
        self.ai_face.set_connected(True)
        self.home_face.add_realtime_event("◉ Connected to Outpost API")

    def on_ws_disconnected(self):
        self.ai_face.set_connected(False)
        self.home_face.add_realtime_event("◉ Disconnected — reconnecting...")

    def on_ws_message(self, data):
        self.ai_face.process_ws_message(data)
        event = data.get("event", "")
        if event in ["task_resolved", "rehearsal_complete", "task_executing",
                     "filter_checked", "virtue_audit_complete"]:
            msg = data.get("message") or data.get("outcome") or event
            self.home_face.add_realtime_event(f"{event}: {str(msg)[:60]}")
        if data.get("type") == "system_snapshot":
            arduino = data.get("arduino_connected", False)
            self.ai_face.set_arduino(arduino)
            self.profile_face.set_conductor(arduino)

    # ── Directive API calls ──
    def send_directive(self, payload):
        try:
            r = requests.post(
                f"{OUTPOST_API}/api/v1/directives",
                json=payload, timeout=10
            )
            if r.ok:
                result = r.json()
                self.ai_face.active_directive_id = result.get("directive_id")
        except Exception as e:
            self.ai_face.add_reasoning(f"⚠ Send failed — {e}")

    def send_clarify(self, payload):
        try:
            requests.post(
                f"{OUTPOST_API}/api/v1/clarify",
                json=payload, timeout=5
            )
        except Exception as e:
            self.ai_face.add_reasoning(f"⚠ Clarify failed — {e}")

    def send_abort(self, directive_id):
        try:
            requests.post(
                f"{OUTPOST_API}/api/v1/abort",
                json={"directive_id": directive_id}, timeout=5
            )
        except Exception as e:
            self.ai_face.add_reasoning(f"⚠ Abort failed — {e}")

    # ── User actions ──
    def change_password(self):
        ChangePasswordDialog(self.username, self).exec_()

    def update_key(self):
        reply = QMessageBox.question(
            self, "Update Key",
            f"Re-provision the USB key for '{self.username}' with the current network address?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            try:
                r = requests.post(
                    f"{OUTPOST_API}/api/v1/key/reprovision",
                    json={"username": self.username},
                    timeout=40
                )
                if r.ok:
                    QMessageBox.information(self, "Success", "Key updated. Re-insert your drive and reload the app.")
                else:
                    QMessageBox.warning(self, "Failed", f"API returned {r.status_code}: {r.text}")
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))

    def logout(self):
        reply = QMessageBox.question(
            self, "Log Out", "Log out and stop the current session?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.ws_worker.stop()
            clear_current_user()
            try:
                env = os.environ.copy()
                env["DOCKER_HOST"] = DOCKER_SOCK
                subprocess.run(["/opt/homebrew/bin/docker", "stop", "flask-app"], timeout=10, env=env)
                subprocess.run(["/opt/homebrew/bin/docker", "rm",   "flask-app"], timeout=5,  env=env)
            except Exception:
                pass
            self.close()

    def delete_user(self):
        reply = QMessageBox.warning(
            self, "Delete User",
            f"Permanently delete '{self.username}' and all associated data?\nThis cannot be undone.",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            try:
                with sqlite3.connect(USER_DB_PATH) as conn:
                    c = conn.cursor()
                    c.execute("DELETE FROM users WHERE username=?", (self.username,))
                    conn.commit()
                user_db = os.path.join(INSTANCE_DIR, f"{self.username}.db")
                if os.path.exists(user_db):
                    os.remove(user_db)
                clear_current_user()
                QMessageBox.information(self, "Deleted", f"User '{self.username}' removed.")
                self.ws_worker.stop()
                self.close()
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))

    def closeEvent(self, event):
        self.ws_worker.stop()
        event.accept()


# -------------------- Launch --------------------
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    sys.exit(app.exec_())