"""
api/routes/compiler.py
ROG compiler (ASUS GA502D, 192.168.0.103) endpoints.
Compiler runs compile_service.py (FastAPI port 8001) in WSL2.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from core.auth import verify_token
from core.rog_wake import wake_rog
from pydantic import BaseModel
from typing import Optional
from datetime import datetime, timezone
import redis, json, httpx

ROG_API = "http://192.168.0.103:8001"
router  = APIRouter()

class CompileRequest(BaseModel):
    source: str
    language: Optional[str] = "c"
    flags: Optional[list] = []

@router.get("/compiler/status")
async def compiler_status(user=Depends(verify_token)):
    r  = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
    hb = r.get("compiler:heartbeat")
    if not hb:
        return {"status": "offline", "live": False, "node": "asus_rog"}
    try:
        data = json.loads(hb)
        is_live = bool(data.get("live", False))
        return {"status": "live" if is_live else "offline",
                "live":   is_live,          # HP Tauri uses data.live ?? false
                "node":   data.get("node",  "asus_rog"),
                "gpu":    data.get("gpu",   "unknown"),
                "last_heartbeat": data.get("ts")}
    except Exception:
        return {"status": "unknown", "live": False, "node": "asus_rog"}

@router.post("/compiler/wake")
async def wake_compiler(user=Depends(verify_token)):
    result = wake_rog()
    return {"ok": result, "message": "WoL packet sent to 192.168.0.103"}

@router.post("/compiler/compile")
async def submit_compile(req: CompileRequest, user=Depends(verify_token)):
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(f"{ROG_API}/compile",
                json={"source": req.source, "language": req.language,
                      "flags": req.flags})
            return resp.json()
    except httpx.ConnectError:
        raise HTTPException(503, detail="Compiler offline — wake ROG first")

@router.post("/compiler/heartbeat")
async def compiler_heartbeat(request: Request):
    """
    Called by start_compiler.sh on ROG when compile service starts.
    No auth required — internal LAN call from ROG.
    Stores heartbeat in Redis key: compiler:heartbeat (5-min TTL)
    """
    try:
        body = await request.json()
    except Exception:
        body = {}
    from fastapi import Request as _Req
    from datetime import datetime, timezone
    payload = {
        "live":   body.get("live", True),
        "node":   body.get("node", "asus_rog"),
        "gpu":    body.get("gpu",  "unknown"),
        "status": body.get("status", "unknown"),
        "ts":     datetime.now(timezone.utc).isoformat()
    }
    r2 = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
    r2.set("compiler:heartbeat", json.dumps(payload), ex=300)  # 5-min TTL
    return {"ok": True, "received": payload}
