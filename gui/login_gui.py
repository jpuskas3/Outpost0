import sqlite3
import os
import sys
import subprocess
import logging
import shutil
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QFormLayout,
    QLineEdit, QPushButton, QComboBox, QMessageBox
)

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

BASE_DIR          = os.path.expanduser("~/outpost")
USERS_DB          = os.path.join(BASE_DIR, "4instance", "users.db")
INSTANCE_DIR      = os.path.join(BASE_DIR, "instance")
TMP_DIR           = os.path.join(BASE_DIR, "tmp")
CURRENT_USER_FILE = os.path.join(TMP_DIR, "current_user.txt")
WHEELHOUSE        = os.path.join(BASE_DIR, "gui", "wheelhouse.py")
KEY_WRITER        = os.path.join(BASE_DIR, "api", "core", "key_writer.py")
VENV_PYTHON       = os.path.join(BASE_DIR, "api", "venv", "bin", "python3")


class LoginGUI(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Outpost Login")
        self.setGeometry(100, 100, 300, 250)

        os.makedirs(INSTANCE_DIR, exist_ok=True)
        os.makedirs(TMP_DIR, exist_ok=True)

        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        self.layout = QVBoxLayout(self.central_widget)
        self.form_layout = QFormLayout()

        self.username_combo = QComboBox()
        self.username_combo.setEditable(True)
        self.populate_usernames()
        self.form_layout.addRow("Username:", self.username_combo)

        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.Password)
        self.form_layout.addRow("Password:", self.password_input)

        self.login_button    = QPushButton("Login")
        self.register_button = QPushButton("Register")
        self.login_button.clicked.connect(self.login)
        self.register_button.clicked.connect(self.register)

        # Press Enter on password field to trigger login
        self.password_input.returnPressed.connect(self.login)

        self.layout.addLayout(self.form_layout)
        self.layout.addWidget(self.login_button)
        self.layout.addWidget(self.register_button)
        self.layout.addStretch()

    def populate_usernames(self):
        self.username_combo.clear()
        try:
            with sqlite3.connect(USERS_DB) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT username FROM users ORDER BY username")
                users = [row[0] for row in cursor.fetchall()]
            self.username_combo.addItems(users)
            logger.debug(f"Populated usernames: {users}")
        except sqlite3.Error as e:
            logger.error(f"Failed to populate usernames: {str(e)}")
            QMessageBox.warning(self, "Error", f"Could not load usernames: {str(e)}")

    def login(self):
        username = self.username_combo.currentText().strip()
        password = self.password_input.text().strip()

        if not username or not password:
            QMessageBox.warning(self, "Error", "Please enter both username and password")
            return

        try:
            with sqlite3.connect(USERS_DB) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT password FROM users WHERE username = ?", (username,))
                result = cursor.fetchone()

            if result and result[0] == password:
                self.create_user_databases(username, password)
                self.write_current_user(username)
                logger.info(f"Login successful for {username}")
                self.close()
                subprocess.Popen([sys.executable, WHEELHOUSE])
            else:
                logger.warning(f"Invalid login attempt for {username}")
                QMessageBox.warning(self, "Error", "Invalid username or password")
        except sqlite3.Error as e:
            logger.error(f"Login error: {str(e)}")
            QMessageBox.critical(self, "Error", f"Login failed: {str(e)}")

    def register(self):
        username = self.username_combo.currentText().strip()
        password = self.password_input.text().strip()

        if not username or not password:
            QMessageBox.warning(self, "Error", "Please enter both username and password")
            return

        try:
            with sqlite3.connect(USERS_DB) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO users (username, password) VALUES (?, ?)",
                    (username, password)
                )
                conn.commit()
            logger.info(f"Registered user {username}")
            self.create_user_databases(username, password)
            self.write_current_user(username)
            self.populate_usernames()
            QMessageBox.information(self, "Success", f"User {username} registered")

            # ── Key provisioning ──────────────────────────────────────────────
            # Prompt user to plug in their USB-C/USB-A drive for key encoding.
            # The drive must be inserted before clicking OK.
            reply = QMessageBox.question(
                self,
                "Provision Outpost Key",
                "Registration complete.\n\n"
                "Now insert your USB drive (USB-A side into this Mac)\n"
                "to encode it as your Outpost key.\n\n"
                "Click OK once the drive is plugged in.",
                QMessageBox.Ok | QMessageBox.Cancel
            )

            if reply == QMessageBox.Ok:
                self.provision_key(username)
            else:
                logger.info(f"Key provisioning skipped for {username}")
                QMessageBox.information(
                    self,
                    "Key Provisioning Skipped",
                    "You can provision your key later by re-running registration.\n"
                    "Remote access will not work until a key is provisioned."
                )

            # Launch wheelhouse after registration
            subprocess.Popen([sys.executable, WHEELHOUSE])

        except sqlite3.IntegrityError:
            logger.warning(f"Username {username} already exists")
            QMessageBox.warning(self, "Error", "Username already exists")
        except sqlite3.Error as e:
            logger.error(f"Registration error: {str(e)}")
            QMessageBox.critical(self, "Error", f"Registration failed: {str(e)}")

    def provision_key(self, username):
        """
        Run key_writer.py for this user.
        Writes credential package to the inserted USB drive.
        Pushes token hash to Samsung gateway.
        """
        drive_path = "/Volumes/JV"
        if not os.path.exists(drive_path):
            QMessageBox.critical(
                self,
                "Drive Not Found",
                f"No drive found at {drive_path}.\n\n"
                "Make sure the USB-A side is plugged into the Mac mini.\n"
                "Key provisioning was not completed."
            )
            logger.error("Key provisioning failed — drive not found at /Volumes/JV")
            return

        logger.info(f"Starting key provisioning for {username}")

        try:
            result = subprocess.run(
                [VENV_PYTHON, KEY_WRITER, "--user", username],
                capture_output=True,
                text=True,
                timeout=120
            )

            if result.returncode == 0:
                logger.info(f"Key provisioning successful for {username}")
                logger.debug(result.stdout)
                QMessageBox.information(
                    self,
                    "Key Provisioned",
                    f"Outpost key successfully written to drive.\n\n"
                    f"Your USB drive is now the key for {username}.\n"
                    f"The USB-C end connects to your iPhone for remote access."
                )
            else:
                logger.error(f"Key provisioning failed: {result.stderr}")
                QMessageBox.critical(
                    self,
                    "Key Provisioning Failed",
                    f"The key writer encountered an error:\n\n{result.stderr}\n\n"
                    "Remote access will not work until a key is provisioned."
                )

        except subprocess.TimeoutExpired:
            logger.error("Key provisioning timed out")
            QMessageBox.critical(
                self,
                "Key Provisioning Timed Out",
                "The key writer took too long to complete.\n"
                "Check that the drive is inserted and the network is up."
            )
        except Exception as e:
            logger.error(f"Key provisioning exception: {str(e)}")
            QMessageBox.critical(
                self,
                "Key Provisioning Error",
                f"Unexpected error during key provisioning:\n\n{str(e)}"
            )

    def create_user_databases(self, username, password):
        user_db   = os.path.join(INSTANCE_DIR, f"{username}.db")
        target_db = os.path.join(INSTANCE_DIR, "user.db")

        try:
            with sqlite3.connect(user_db) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "CREATE TABLE IF NOT EXISTS users "
                    "(username TEXT PRIMARY KEY, password TEXT NOT NULL)"
                )
                cursor.execute(
                    "CREATE TABLE IF NOT EXISTS session_log "
                    "(timestamp TEXT, state TEXT)"
                )
                cursor.execute(
                    "INSERT OR REPLACE INTO users (username, password) VALUES (?, ?)",
                    (username, password)
                )
                conn.commit()
            os.chmod(user_db, 0o664)
            logger.debug(f"Created/populated {user_db}")

            shutil.copyfile(user_db, target_db)
            os.chmod(target_db, 0o664)
            logger.debug(f"Copied {user_db} to {target_db}")
        except (sqlite3.Error, OSError) as e:
            logger.error(f"Failed to create user databases: {str(e)}")
            raise

    def write_current_user(self, username):
        try:
            with open(CURRENT_USER_FILE, "w") as f:
                f.write(username)
            os.chmod(CURRENT_USER_FILE, 0o664)
            logger.debug(f"Wrote {username} to {CURRENT_USER_FILE}")
        except OSError as e:
            logger.error(f"Failed to write current_user.txt: {str(e)}")
            raise


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = LoginGUI()
    window.show()
    sys.exit(app.exec_())