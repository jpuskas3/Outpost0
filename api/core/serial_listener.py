import json
import uuid
import redis
import serial
import serial.tools.list_ports
from datetime import datetime, timezone
from time import sleep

r = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)

BAUD_RATE = 9600
RECONNECT_DELAY = 5

# ─────────────────────────────────────────────
# REFLECTIVE FILTER INTERFACE
# The Arduino is not peripheral hardware.
# It is a physical node in the reasoning pipeline.
# Its job: observe physical reality and report it
# back into the reasoning pipeline with integrity.
#
# The filter_report it produces is consumed by the
# execution engine to determine:
#   1. Whether the AI's current understanding passes
#      integrity against physical reality
#   2. Whether forward or backward traversal is needed
#
# It does not orchestrate. It does not approve.
# It observes, reports, and grounds.
# ─────────────────────────────────────────────

INTEGRITY_EVENTS = {
    "conductor_ready": True,
    "heartbeat": True,
    "matrix_loaded": True,
    "cue_fired": True,
    "matrix_complete": True,
}

INTEGRITY_FAILURES = {
    "error": "Arduino reported error state",
    "fault": "Arduino reported fault condition",
    "mismatch": "Arduino state mismatch with expected"
}


def find_arduino_port() -> str | None:
    ports = serial.tools.list_ports.comports()
    for port in ports:
        desc = (port.description or "").lower()
        hwid = (port.hwid or "").lower()
        if any(k in desc or k in hwid for k in [
            "arduino", "usbmodem", "usbserial",
            "ch340", "cp210", "2341:0043", "2341:0001"
        ]):
            print(f"[serial] Arduino detected: {port.device} — {port.description}")
            return port.device
    return None


def parse_event(raw_line: str) -> dict | None:
    raw_line = raw_line.strip()
    if not raw_line:
        return None
    try:
        data = json.loads(raw_line)
        data["_raw"] = raw_line
        data["_parsed"] = True
        return data
    except json.JSONDecodeError:
        return {
            "event": "raw_output",
            "_raw": raw_line,
            "_parsed": False
        }


def evaluate_integrity(event: dict) -> dict:
    """
    Evaluates whether an Arduino event represents a state
    that passes integrity for the reasoning pipeline.

    Returns a filter_report dict:
    {
        state: str,
        passed_integrity: bool,
        failure_reason: str|null,
        raw_event: dict
    }

    This report is written to Redis so the execution engine
    can consume it when making traversal direction decisions.
    """
    event_type = event.get("event", "unknown")

    # Check for known failure conditions
    for failure_key, failure_reason in INTEGRITY_FAILURES.items():
        if failure_key in event_type.lower():
            return {
                "state": event_type,
                "passed_integrity": False,
                "failure_reason": failure_reason,
                "raw_event": event
            }

    # Check for known integrity-passing events
    passed = INTEGRITY_EVENTS.get(event_type, False)

    # Raw unparsed output does not pass integrity
    if event_type == "raw_output":
        passed = False

    return {
        "state": event_type,
        "passed_integrity": passed,
        "failure_reason": None if passed else f"Unrecognised event type: {event_type}",
        "raw_event": event
    }


def handle_event(event: dict, port: str):
    event_type = event.get("event", "unknown")
    now = datetime.now(timezone.utc).isoformat()

    # ── Evaluate integrity ──
    filter_report = evaluate_integrity(event)

    record = {
        "record_id": str(uuid.uuid4()),
        "source": "arduino",
        "port": port,
        "event_type": event_type,
        "payload": event,
        "filter_report": filter_report,
        "timestamp": now
    }

    # Store record with 24hr TTL
    r.setex(
        f"arduino:{record['record_id']}",
        86400,
        json.dumps(record)
    )

    # ── Write current filter state for execution engine ──
    # This is what the execution engine reads when deciding
    # whether to proceed forward or trigger backward traversal
    r.set("arduino:filter_report", json.dumps({
        **filter_report,
        "timestamp": now,
        "port": port
    }))

    # Publish full event
    r.publish("events:orchestration", json.dumps({
        "event": "arduino_event",
        "record_id": record["record_id"],
        "event_type": event_type,
        "filter_report": filter_report,
        "payload": event,
        "timestamp": now
    }))

    # ── Special handling per event type ──
    if event_type == "heartbeat":
        r.setex("arduino:heartbeat", 120, json.dumps({
            "uptime_ms": event.get("uptime_ms"),
            "last_seen": now,
            "port": port,
            "integrity": filter_report["passed_integrity"]
        }))

    elif event_type == "cue_fired":
        r.publish("events:orchestration", json.dumps({
            "event": "conductor_cue_fired",
            "row": event.get("row"),
            "gpio": event.get("gpio"),
            "condition": event.get("condition"),
            "value": event.get("value"),
            "filter_report": filter_report,
            "timestamp": now
        }))
        print(
            f"[serial] CUE FIRED — row {event.get('row')} "
            f"gpio {event.get('gpio')} — integrity: {filter_report['passed_integrity']}"
        )

    elif event_type == "matrix_complete":
        r.publish("events:orchestration", json.dumps({
            "event": "orchestration_complete",
            "rows_fired": event.get("rows_fired"),
            "rows_total": event.get("rows_total"),
            "filter_report": filter_report,
            "timestamp": now
        }))

    elif not filter_report["passed_integrity"]:
        # Integrity failure — signal to execution engine
        r.publish("events:filter_failure", json.dumps({
            "event": "filter_integrity_failure",
            "filter_report": filter_report,
            "timestamp": now
        }))
        print(f"[serial] INTEGRITY FAILURE — {filter_report['failure_reason']}")

    else:
        print(f"[serial] EVENT — {event_type} — integrity: {filter_report['passed_integrity']}")


def listen(port: str):
    print(f"[serial] Connecting to {port} at {BAUD_RATE} baud")
    try:
        with serial.Serial(port, BAUD_RATE, timeout=1) as ser:
            print(f"[serial] Connected — reflective filter active")
            r.publish("events:orchestration", json.dumps({
                "event": "arduino_connected",
                "port": port,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }))
            while True:
                try:
                    line = ser.readline().decode("utf-8", errors="replace")
                    if line:
                        event = parse_event(line)
                        if event:
                            handle_event(event, port)
                except serial.SerialException as e:
                    print(f"[serial] Read error — {e}")
                    break
    except serial.SerialException as e:
        print(f"[serial] Connection failed — {e}")


def run_listener():
    print(f"[serial] Reflective filter listener starting — "
          f"{datetime.now(timezone.utc).isoformat()}")
    while True:
        port = find_arduino_port()
        if port is None:
            print(f"[serial] Arduino not detected — retrying in {RECONNECT_DELAY}s")
            sleep(RECONNECT_DELAY)
            continue
        listen(port)
        print(f"[serial] Disconnected — retrying in {RECONNECT_DELAY}s")
        sleep(RECONNECT_DELAY)


def check_heartbeat() -> dict:
    raw = r.get("arduino:heartbeat")
    if raw:
        return json.loads(raw)
    return {"status": "no_heartbeat", "arduino": "not_connected"}


def get_filter_report() -> dict:
    """
    Returns the most recent filter report from the Arduino.
    Called by the execution engine before processing any directive.
    """
    raw = r.get("arduino:filter_report")
    if raw:
        return json.loads(raw)
    return {
        "state": "no_report",
        "passed_integrity": False,
        "failure_reason": "No filter report available — Arduino not connected",
        "raw_event": {}
    }


if __name__ == "__main__":
    run_listener()