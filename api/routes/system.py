"""
api/routes/system.py
System status, gateway heartbeat, and resolution endpoints.
"""
from fastapi import APIRouter, Depends, Request, HTTPException
from core.auth import verify_token
from core.ledger import get_recent_resolutions, get_drift_report
from core.serial_listener import check_heartbeat
import redis, subprocess, json
from datetime import datetime, timezone

router = APIRouter()

@router.get("/system/health")
async def health():
    return {"status": "sovereign", "node": "mac_mini",
            "timestamp": datetime.now(timezone.utc).isoformat()}

@router.get("/system/status")
async def system_status(user=Depends(verify_token)):
    r = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
    try:
        queue_depth = r.llen("directive:queue")
        task_depth  = r.zcard("scheduled:tasks")
        not_passed  = r.llen("directive:not_passed")
        compiler_hb = r.get("compiler:heartbeat")
        gateway_hb  = r.get("gateway:samsung:heartbeat")
    except Exception:
        queue_depth = task_depth = not_passed = 0
        compiler_hb = gateway_hb = None

    compiler_status = "unknown"
    if compiler_hb:
        try:
            data = json.loads(compiler_hb)
            compiler_status = "live" if data.get("live") else "offline"
        except Exception:
            pass

    gateway_status = "unknown"
    if gateway_hb:
        try:
            data = json.loads(gateway_hb)
            gateway_status = "live" if data.get("live") else "offline"
        except Exception:
            pass

    return {
        "node": "mac_mini",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "queues": {
            "directive_queue": queue_depth,
            "scheduled_tasks": task_depth,
            "not_passed": not_passed
        },
        "arduino": check_heartbeat(),
        "compiler": compiler_status,
        "gateway": gateway_status,
        "drift": get_drift_report()
    }

@router.get("/system/resolutions")
async def system_resolutions(limit: int = 20, user=Depends(verify_token)):
    return get_recent_resolutions(limit)

@router.post("/gateway/heartbeat")
async def gateway_heartbeat(request: Request):
    """
    Called by Samsung outpost-heartbeat.py every 30 seconds.
    No auth required — Samsung uses token gate, not JWT.
    Stores heartbeat in Redis key: gateway:samsung:heartbeat
    """
    try:
        body = await request.json()
    except Exception:
        body = {}

    payload = {
        "node":  body.get("node", "samsung"),
        "ip":    body.get("ip",   "192.168.0.105"),
        "port":  body.get("port", 80),
        "live":  True,
        "ts":    datetime.now(timezone.utc).isoformat()
    }

    r = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
    r.set("gateway:samsung:heartbeat", json.dumps(payload), ex=120)  # 2-min TTL

    return {"ok": True, "received": payload}

@router.post("/system/restart/{service}")
async def restart_service(service: str, user=Depends(verify_token)):
    allowed = [
        "outpost_api", "contemplation_engine", "execution_engine",
        "task_engine", "virtue_gate", "rog_wake", "serial_listener",
        "library_service", "media_service", "spatial_service"
    ]
    if service not in allowed:
        raise HTTPException(400, detail=f"Not restartable: {service}")
    import os
    conf = os.path.expanduser("~/outpost/supervisord.conf")
    result = subprocess.run(
        ["supervisorctl", "-c", conf, "restart", service],
        capture_output=True, text=True
    )
    return {"service": service, "ok": result.returncode == 0,
            "output": result.stdout.strip()}
