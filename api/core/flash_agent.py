import json
import uuid
import subprocess
import requests
import redis
from datetime import datetime, timezone
from pathlib import Path
from core.serial_listener import find_arduino_port

r = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)

ROG_IP = "10.0.0.129"
ROG_COMPILE_URL = f"http://{ROG_IP}:8001/compile"

ARDUINO_FQBN = "arduino:avr:uno"
SKETCH_DIR = Path.home() / "outpost" / "sketches"
SKETCH_DIR.mkdir(parents=True, exist_ok=True)


# ─────────────────────────────────────────────
# ROG COMPILE — dispatch to ASUS ROG GPU
# ─────────────────────────────────────────────

def compile_via_rog(directive_spec: dict) -> dict | None:
    """
    Sends directive spec to ASUS ROG compile service.
    Returns compiled matrix payload or None if ROG unavailable.
    """
    try:
        res = requests.post(ROG_COMPILE_URL, json=directive_spec, timeout=30)
        if res.status_code == 200:
            print(f"[flash_agent] Matrix compiled by ROG — {directive_spec.get('directive_id','')[:8]}")
            return res.json()
        return None
    except Exception as e:
        print(f"[flash_agent] ROG unavailable — {e}")
        return None


def rog_available() -> bool:
    try:
        res = requests.get(f"http://{ROG_IP}:8001/health", timeout=5)
        return res.status_code == 200
    except Exception:
        return False


# ─────────────────────────────────────────────
# SKETCH WRITER — matrix payload to Arduino C++
# ─────────────────────────────────────────────

def write_sketch(matrix_payload: dict) -> Path:
    sketch_id = str(uuid.uuid4())[:8]
    sketch_path = SKETCH_DIR / f"matrix_{sketch_id}"
    sketch_path.mkdir(parents=True, exist_ok=True)
    sketch_file = sketch_path / f"matrix_{sketch_id}.ino"

    rows = matrix_payload.get("rows", [])
    version = matrix_payload.get("version", "unknown")
    directive_id = matrix_payload.get("directive_id", "unknown")

    condition_blocks = []
    setup_blocks = []

    for i, row in enumerate(rows):
        gpio = row.get("gpio", 13)
        condition = row.get("condition", "true")
        action = row.get("action", "HIGH")
        duration_ms = row.get("duration_ms", 1000)
        setup_blocks.append(f"  pinMode({gpio}, OUTPUT);")
        condition_blocks.append(f"""
  // Row {i}: {condition}
  if ({condition}) {{
    digitalWrite({gpio}, {action});
    delay({duration_ms});
    Serial.println("{{\\"event\\":\\"cue_fired\\",\\"row\\":{i},\\"gpio\\":{gpio},\\"condition\\":\\"{condition}\\"}}");
  }}""")

    setup_code = "\n".join(setup_blocks) if setup_blocks else "  pinMode(LED_BUILTIN, OUTPUT);"
    loop_code = "\n".join(condition_blocks) if condition_blocks else """
  // Default heartbeat — no matrix loaded
  digitalWrite(LED_BUILTIN, HIGH);
  delay(1000);
  digitalWrite(LED_BUILTIN, LOW);
  delay(1000);"""

    sketch_code = f"""
// Outpost Arduino Conductor
// Matrix version: {version}
// Directive: {directive_id}
// Generated: {datetime.now(timezone.utc).isoformat()}

void setup() {{
  Serial.begin(9600);
{setup_code}
  Serial.println("{{\\"event\\":\\"matrix_loaded\\",\\"version\\":\\"{version}\\",\\"rows\\":{len(rows)}}}");
}}

void loop() {{
  unsigned long uptime = millis();
  if (uptime % 60000 < 100) {{
    Serial.println("{{\\"event\\":\\"heartbeat\\",\\"uptime_ms\\":" + String(uptime) + "}}");
  }}
{loop_code}
  Serial.println("{{\\"event\\":\\"matrix_complete\\",\\"rows_fired\\":{len(rows)},\\"rows_total\\":{len(rows)}}}");
  delay(500);
}}
"""
    sketch_file.write_text(sketch_code)
    return sketch_path


# ─────────────────────────────────────────────
# FLASH — compile via ROG if available,
# fallback to local arduino-cli, flash to Arduino
# ─────────────────────────────────────────────

def check_arduino_cli() -> bool:
    try:
        result = subprocess.run(
            ["arduino-cli", "version"],
            capture_output=True, text=True, timeout=10
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def flash_matrix(directive_spec: dict) -> dict:
    """
    Full pipeline:
    1. Try ROG compile service first
    2. Fall back to local sketch write if ROG unavailable
    3. Flash to Arduino via USB
    """
    now = datetime.now(timezone.utc).isoformat()
    directive_id = directive_spec.get("directive_id", "unknown")
    flash_id = str(uuid.uuid4())

    # ── Step 1: Compile via ROG or build locally ──
    matrix_payload = None
    if rog_available():
        matrix_payload = compile_via_rog(directive_spec)
        if matrix_payload:
            print(f"[flash_agent] Using ROG-compiled matrix")

    if not matrix_payload:
        print(f"[flash_agent] ROG unavailable — building local sketch")
        matrix_payload = directive_spec  # use spec directly as payload

    # ── Step 2: Write sketch ──
    sketch_path = write_sketch(matrix_payload)

    # ── Step 3: Check arduino-cli ──
    if not check_arduino_cli():
        result = {
            "flash_id": flash_id,
            "directive_id": directive_id,
            "status": "failed",
            "reason": "arduino-cli not installed",
            "timestamp": now
        }
        _publish_result(result)
        return result

    # ── Step 4: Check port ──
    port = find_arduino_port()
    if not port:
        result = {
            "flash_id": flash_id,
            "directive_id": directive_id,
            "status": "failed",
            "reason": "Arduino not detected on any USB port",
            "timestamp": now
        }
        _publish_result(result)
        return result

    # ── Step 5: Compile sketch ──
    print(f"[flash_agent] Compiling sketch")
    compile_result = subprocess.run(
        ["arduino-cli", "compile", "--fqbn", ARDUINO_FQBN, str(sketch_path)],
        capture_output=True, text=True, timeout=120
    )
    if compile_result.returncode != 0:
        result = {
            "flash_id": flash_id,
            "directive_id": directive_id,
            "status": "failed",
            "reason": f"Compile error: {compile_result.stderr[:500]}",
            "timestamp": now
        }
        _publish_result(result)
        return result

    # ── Step 6: Flash ──
    print(f"[flash_agent] Flashing to {port}")
    flash_result = subprocess.run(
        ["arduino-cli", "upload", "-p", port,
         "--fqbn", ARDUINO_FQBN, str(sketch_path)],
        capture_output=True, text=True, timeout=60
    )
    if flash_result.returncode != 0:
        result = {
            "flash_id": flash_id,
            "directive_id": directive_id,
            "status": "failed",
            "reason": f"Flash error: {flash_result.stderr[:500]}",
            "port": port,
            "timestamp": now
        }
        _publish_result(result)
        return result

    # ── Success ──
    result = {
        "flash_id": flash_id,
        "directive_id": directive_id,
        "status": "success",
        "port": port,
        "sketch_path": str(sketch_path),
        "rows_loaded": len(matrix_payload.get("rows", [])),
        "version": matrix_payload.get("version"),
        "compiled_by": "asus_rog" if rog_available() else "mac_mini",
        "flashed_at": now
    }

    r.setex(f"flash:{flash_id}", 86400 * 7, json.dumps(result))
    r.set("flash:latest", json.dumps(result))
    _publish_result(result)
    print(f"[flash_agent] SUCCESS — {flash_id} — {port}")
    return result


def _publish_result(result: dict):
    r.publish("events:orchestration", json.dumps({
        "event": "matrix_flashed",
        **result
    }))


if __name__ == "__main__":
    print("[flash_agent] ROG available:", rog_available())
    print("[flash_agent] arduino-cli available:", check_arduino_cli())
    print("[flash_agent] Arduino port:", find_arduino_port())
    sketch = write_sketch({"directive_id": "test-001", "version": "0.0.1", "rows": []})
    print(f"[flash_agent] Test sketch written to {sketch}")