from fastapi import APIRouter, Depends, HTTPException
from datetime import datetime
from models.directive import Directive, DirectiveResponse
from core.auth import verify_token
import redis
import requests
import json
import uuid

router = APIRouter()

r = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)

ROG_URL = "http://10.0.0.129:8001/health"


def check_redis():
    try:
        r.ping()
    except redis.ConnectionError:
        raise HTTPException(status_code=503, detail="Memory bus unavailable")


@router.post("/directive", response_model=DirectiveResponse)
async def receive_directive(
    directive: Directive,
    user_id: str = Depends(verify_token)
):
    check_redis()
    directive.directive_id = str(uuid.uuid4())
    directive.created_at = datetime.utcnow()
    payload = directive.model_dump(mode="json")
    payload["received_from"] = user_id
    r.lpush("directive:queue", json.dumps(payload))
    r.setex(
        f"directive:{directive.directive_id}",
        86400,
        json.dumps(payload)
    )
    event = {
        "event": "directive_received",
        "directive_id": directive.directive_id,
        "domain": directive.domain,
        "urgency": directive.urgency,
        "timestamp": datetime.utcnow().isoformat(),
        "user_id": user_id
    }
    r.publish("events:orchestration", json.dumps(event))
    return DirectiveResponse(
        directive_id=directive.directive_id,
        status="queued",
        message="Directive received, virtue check pending",
        queued_at=datetime.utcnow()
    )


@router.get("/directive/{directive_id}")
async def get_directive(
    directive_id: str,
    user_id: str = Depends(verify_token)
):
    check_redis()
    record = r.get(f"directive:{directive_id}")
    if not record:
        raise HTTPException(status_code=404, detail="Directive not found")
    return json.loads(record)


@router.get("/directive/queue/depth")
async def queue_depth(user_id: str = Depends(verify_token)):
    check_redis()
    depth = r.llen("directive:queue")
    return {"queue_depth": depth, "checked_at": datetime.utcnow().isoformat()}


@router.get("/compiler/status")
async def compiler_status():
    try:
        data = r.get("compiler:heartbeat")
        if data:
            return json.loads(data)
        return {"live": False}
    except Exception:
        return {"live": False}

@router.post("/compiler/heartbeat")
async def compiler_heartbeat(payload: dict):
    """ROG calls this when compile service comes online."""
    r.setex("compiler:heartbeat", 120, json.dumps({
        "live": payload.get("live", False),
        "node": payload.get("node", "asus_rog"),
        "gpu": payload.get("gpu", "unknown"),
        "last_seen": datetime.utcnow().isoformat()
    }))
    print(f"[compiler] Heartbeat received from ROG — live: {payload.get('live')}")
    r.publish("events:orchestration", json.dumps({
        "event": "compiler_online",
        "node": payload.get("node", "asus_rog"),
        "gpu": payload.get("gpu", "unknown"),
        "timestamp": datetime.utcnow().isoformat()
    }))
    return {"received": True}