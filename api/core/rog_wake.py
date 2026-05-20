import sys
sys.stdout.reconfigure(line_buffering=True)
import subprocess
import time
import redis
import json
import requests
from datetime import datetime, timezone

r = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)

SSH_KEY   = "/Users/jp-home/.ssh/outpost_rog"
ROG_USER  = "jpuskas"
ROG_HOST  = "192.168.0.103"
ROG_PORT  = "2222"
ROG_HEALTH = f"http://{ROG_HOST}:8001/health"


def wake_rog():
    print("[rog_wake] Sending wake signal to ASUS ROG...")
    result = subprocess.run([
        "ssh",
        "-i", SSH_KEY,
        "-p", ROG_PORT,
        "-o", "StrictHostKeyChecking=no",
        "-o", "ConnectTimeout=10",
        f"{ROG_USER}@{ROG_HOST}",
        "bash ~/outpost/compiler/start_compiler.sh"
    ], capture_output=True, text=True, timeout=30)

    print(f"[rog_wake] SSH stdout: {result.stdout}")
    if result.stderr:
        print(f"[rog_wake] SSH stderr: {result.stderr}")
    return result.returncode == 0


def check_compiler_live() -> bool:
    try:
        res = requests.get(ROG_HEALTH, timeout=5)
        return res.status_code == 200
    except Exception:
        return False


def push_heartbeat_loop():
    while True:
        if check_compiler_live():
            r.setex("compiler:heartbeat", 120, json.dumps({
                "live": True,
                "node": "asus_rog",
                "gpu": "gtx_1660ti",
                "last_seen": datetime.now(timezone.utc).isoformat()
            }))
            print("[rog_wake] Compiler live")
        else:
            print("[rog_wake] Compiler offline — attempting wake")
            r.setex("compiler:heartbeat", 60, json.dumps({
                "live": False,
                "last_seen": datetime.now(timezone.utc).isoformat()
            }))
            wake_rog()
        time.sleep(30)


if __name__ == "__main__":
    print("[rog_wake] Starting — initial wake sequence")
    wake_rog()
    time.sleep(8)
    push_heartbeat_loop()
