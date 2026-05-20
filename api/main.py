import asyncio
import json
import sqlite3
import os
import subprocess
import urllib.request
import redis.asyncio as aioredis
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, WebSocket, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from routes.directives import router as directive_router
from core.ws_status import ws_endpoint, subscribe_and_broadcast, periodic_snapshot
from core.auth import generate_token
from core.ledger import init_ledger
from core.session_loader import build_forward_context, get_session_stats
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(
    title="Outpost API",
    description="Sovereign AI directive receiver — no external dependencies",
    version="0.2.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(directive_router, prefix="/api/v1", tags=["directives"])


async def run_startup_rehearsal():
    r = aioredis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
    try:
        stats = get_session_stats()
        print(f"[outpost] Rehearsal starting — {stats.get('total_resolutions', 0)} resolutions — {stats.get('spine_anchors', 0)} spine anchors")
        await r.set("rehearsal:state", json.dumps({
            "status": "rehearsing",
            "started_at": datetime.now(timezone.utc).isoformat(),
            "total_resolutions": stats.get("total_resolutions", 0),
            "spine_anchors": stats.get("spine_anchors", 0)
        }))
        loop = asyncio.get_event_loop()
        context = await loop.run_in_executor(None, build_forward_context)
        await r.set("rehearsal:context", context)
        await r.set("rehearsal:state", json.dumps({
            "status": "ready",
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "context_length": len(context),
            "total_resolutions": stats.get("total_resolutions", 0),
            "spine_anchors": stats.get("spine_anchors", 0)
        }))
        await r.publish("events:orchestration", json.dumps({
            "event": "rehearsal_complete",
            "spine_anchors": stats.get("spine_anchors", 0),
            "total_resolutions": stats.get("total_resolutions", 0),
            "context_length": len(context),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }))
        print(f"[outpost] Rehearsal complete — context: {len(context)} chars — AI is warm and ready")
    except Exception as e:
        print(f"[outpost] Rehearsal error — {e}")
        await r.set("rehearsal:state", json.dumps({
            "status": "error",
            "error": str(e),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }))
    finally:
        await r.aclose()


@app.on_event("startup")
async def startup():
    init_ledger()
    asyncio.create_task(subscribe_and_broadcast())
    asyncio.create_task(periodic_snapshot(30))
    asyncio.create_task(run_startup_rehearsal())
    print("[outpost] Outpost API live — rehearsal running — WebSocket ready")


@app.websocket("/ws")
async def websocket_route(websocket: WebSocket):
    asyncio.create_task(run_startup_rehearsal())
    await ws_endpoint(websocket)


# ─────────────────────────────────────────────
# CLARIFY
# ─────────────────────────────────────────────

@app.post("/api/v1/clarify")
async def clarify(request: Request):
    try:
        body = await request.json()
        directive_id = body.get("directive_id")
        clarification = body.get("clarification", "").strip()
        answering_question = body.get("answering_question", False)
        if not directive_id or not clarification:
            return JSONResponse(status_code=400, content={"error": "directive_id and clarification required"})
        r = aioredis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
        try:
            await r.set(f"clarification:answer:{directive_id}", clarification, ex=300)
            await r.publish("events:response", json.dumps({
                "event": "clarification_received",
                "directive_id": directive_id,
                "answering_question": answering_question,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }))
            return JSONResponse(content={"status": "received", "directive_id": directive_id})
        finally:
            await r.aclose()
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@app.post("/api/v1/abort")
async def abort_directive(request: Request):
    try:
        body = await request.json()
        directive_id = body.get("directive_id")
        if not directive_id:
            return JSONResponse(status_code=400, content={"error": "directive_id required"})
        r = aioredis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
        try:
            await r.set(f"directive:abort:{directive_id}", "1", ex=60)
            return JSONResponse(content={"status": "abort_signaled", "directive_id": directive_id})
        finally:
            await r.aclose()
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@app.post("/api/v1/blocked/release")
async def release_blocked(request: Request):
    try:
        body = await request.json()
        directive_id = body.get("directive_id")
        r = aioredis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
        try:
            items = await r.lrange("directive:blocked", 0, -1)
            for item in items:
                try:
                    d = json.loads(item)
                    if d.get("directive_id") == directive_id:
                        await r.lrem("directive:blocked", 1, item)
                        await r.lpush("task:queue", item)
                        break
                except Exception:
                    pass
            return JSONResponse(content={"status": "released"})
        finally:
            await r.aclose()
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@app.post("/api/v1/blocked/discard")
async def discard_blocked(request: Request):
    try:
        body = await request.json()
        directive_id = body.get("directive_id")
        r = aioredis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
        try:
            items = await r.lrange("directive:blocked", 0, -1)
            for item in items:
                try:
                    d = json.loads(item)
                    if d.get("directive_id") == directive_id:
                        await r.lrem("directive:blocked", 1, item)
                        break
                except Exception:
                    pass
            return JSONResponse(content={"status": "discarded"})
        finally:
            await r.aclose()
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


# ─────────────────────────────────────────────
# HEALTH
# ─────────────────────────────────────────────

@app.get("/health")
async def health():
    stats = get_session_stats()
    return {
        "status": "sovereign",
        "node": "mac_mini",
        "version": "0.2.0",
        "memory": stats
    }


# ─────────────────────────────────────────────
# SYSTEM STATUS
# ─────────────────────────────────────────────

@app.get("/api/v1/system/status")
async def system_status():
    try:
        supervisorctl = os.path.expanduser("~/outpost/api/venv/bin/supervisorctl")
        supervisord_conf = os.path.expanduser("~/outpost/supervisord.conf")
        result = subprocess.run(
            [supervisorctl, "-c", supervisord_conf, "status"],
            capture_output=True, text=True, timeout=5
        )
        services = {}
        for line in result.stdout.strip().split("\n"):
            if line.strip():
                parts = line.split()
                if len(parts) >= 2:
                    services[parts[0]] = parts[1]

        r = aioredis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
        try:
            queue_depth   = await r.llen("task:queue")
            blocked_depth = await r.llen("directive:blocked")
            rehearsal_raw = await r.get("rehearsal:state")
            rehearsal     = json.loads(rehearsal_raw) if rehearsal_raw else {}
            compiler_raw  = await r.get("compiler:heartbeat")
            compiler      = json.loads(compiler_raw) if compiler_raw else {"live": False}
            arduino_raw   = await r.get("arduino:state")
            arduino       = json.loads(arduino_raw) if arduino_raw else {"connected": False}
            gateway_raw   = await r.get("gateway:heartbeat")
            gateway       = json.loads(gateway_raw) if gateway_raw else {"live": False}
        finally:
            await r.aclose()

        stats = get_session_stats()

        return {
            "services":    services,
            "queue_depth": queue_depth,
            "blocked":     blocked_depth,
            "rehearsal":   rehearsal,
            "compiler":    compiler,
            "arduino":     arduino,
            "gateway":     gateway,
            "memory":      stats,
            "timestamp":   datetime.now(timezone.utc).isoformat()
        }
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


# ─────────────────────────────────────────────
# RECENT RESOLUTIONS
# ─────────────────────────────────────────────

@app.get("/api/v1/system/resolutions")
async def recent_resolutions():
    try:
        from core.ledger import get_recent_resolutions
        resolutions = get_recent_resolutions(limit=20)
        return {"resolutions": resolutions}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


# ─────────────────────────────────────────────
# ARDUINO STATE
# ─────────────────────────────────────────────

@app.get("/api/v1/system/arduino")
async def arduino_state():
    try:
        r = aioredis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
        try:
            raw = await r.get("arduino:state")
            if raw:
                return json.loads(raw)
            return {"connected": False, "last_reading": None}
        finally:
            await r.aclose()
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


# ─────────────────────────────────────────────
# GATEWAY HEARTBEAT
# ─────────────────────────────────────────────

@app.post("/api/v1/gateway/heartbeat")
async def gateway_heartbeat(request: Request):
    """Samsung gateway calls this every 30 seconds."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    r = aioredis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
    try:
        await r.setex("gateway:heartbeat", 120, json.dumps({
            "live": True,
            "node": body.get("node", "samsung"),
            "ip":   body.get("ip", "192.168.0.105"),
            "port": body.get("port", 80),
            "last_seen": datetime.now(timezone.utc).isoformat()
        }))
        await r.publish("events:orchestration", json.dumps({
            "event": "gateway_online",
            "node": body.get("node", "samsung"),
            "ip":   body.get("ip", "192.168.0.105"),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }))
        return JSONResponse(content={"received": True})
    finally:
        await r.aclose()

@app.get("/api/v1/gateway/status")
async def gateway_status():
    """Returns current gateway heartbeat state."""
    r = aioredis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
    try:
        raw = await r.get("gateway:heartbeat")
        if raw:
            return json.loads(raw)
        return {"live": False, "node": "samsung", "last_seen": None}
    finally:
        await r.aclose()


# ─────────────────────────────────────────────
# KEY REPROVISION
# ─────────────────────────────────────────────

@app.post("/api/v1/key/reprovision")
async def key_reprovision(request: Request):
    """
    Updates the external IP on the existing USB key for the current user.
    Does not regenerate GPG keys or tokens — only updates the IP field
    in both the hidden and visible key files on the drive, then re-pushes
    the existing token hash to Samsung.
    Drive must be mounted at /Volumes/JV.
    """
    try:
        body = await request.json()
        username = body.get("username", "").strip()

        if not username:
            return JSONResponse(status_code=400, content={"error": "username required"})

        # Verify this matches the active local session
        current_user_file = os.path.expanduser("~/outpost/tmp/current_user.txt")
        if not os.path.exists(current_user_file):
            return JSONResponse(status_code=403, content={"error": "No active local session"})
        with open(current_user_file, "r") as f:
            current_user = f.read().strip()
        if current_user != username:
            return JSONResponse(status_code=403, content={"error": "Username does not match active session"})

        # Check drive is mounted
        drive = Path("/Volumes/JV")
        if not drive.exists():
            return JSONResponse(status_code=503, content={"error": "Drive not mounted at /Volumes/JV — insert USB key and try again"})

        # Fetch current external IP
        loop = asyncio.get_event_loop()
        def fetch_ip():
            try:
                with urllib.request.urlopen("https://api.ipify.org", timeout=5) as r:
                    return r.read().decode().strip()
            except Exception:
                fallback = Path("/Users/jp-home/outpost/ddns/last_ip.txt")
                if fallback.exists():
                    return fallback.read_text().strip()
                return None

        external_ip = await loop.run_in_executor(None, fetch_ip)
        if not external_ip:
            return JSONResponse(status_code=503, content={"error": "Could not determine external IP"})

        updated_at = datetime.utcnow().isoformat() + "Z"
        updated_paths = []
        errors = []

        # Update hidden key file
        hidden_key = drive / ".outpost" / username / "outpost.key"
        if hidden_key.exists():
            try:
                with open(hidden_key, "r") as f:
                    key_data = json.load(f)
                key_data["external_ip"] = external_ip
                key_data["updated_at"] = updated_at
                with open(hidden_key, "w") as f:
                    json.dump(key_data, f, indent=2)
                os.chmod(hidden_key, 0o600)
                updated_paths.append(str(hidden_key))
            except Exception as e:
                errors.append(f"Hidden key: {e}")
        else:
            errors.append("Hidden key not found — drive may need full provisioning")

        # Update visible key file
        visible_key = drive / "Outpost" / "outpost.key"
        if visible_key.exists():
            try:
                with open(visible_key, "r") as f:
                    key_data = json.load(f)
                key_data["external_ip"] = external_ip
                key_data["updated_at"] = updated_at
                with open(visible_key, "w") as f:
                    json.dump(key_data, f, indent=2)
                os.chmod(visible_key, 0o600)
                updated_paths.append(str(visible_key))
            except Exception as e:
                errors.append(f"Visible key: {e}")
        else:
            errors.append("Visible key not found at /Volumes/JV/Outpost/outpost.key")

        # Update manifest
        manifest_path = drive / ".outpost" / username / "outpost_manifest.json"
        if manifest_path.exists():
            try:
                with open(manifest_path, "r") as f:
                    manifest = json.load(f)
                manifest["external_ip"] = external_ip
                manifest["updated_at"] = updated_at
                with open(manifest_path, "w") as f:
                    json.dump(manifest, f, indent=2)
            except Exception as e:
                errors.append(f"Manifest: {e}")

        # Re-push existing token hash to Samsung
        token_hash_path = Path("/Users/jp-home/outpost/gateway/token.hash")
        gateway_pushed = False
        if token_hash_path.exists():
            try:
                with open(token_hash_path, "r") as f:
                    stored = json.load(f)
                token_hash = stored.get("token_hash")
                if token_hash:
                    sync_script = Path("/Users/jp-home/outpost/scripts/push_token_to_gateway.sh")
                    if sync_script.exists():
                        result = subprocess.run(
                            ["bash", str(sync_script), token_hash, username],
                            capture_output=True, timeout=15
                        )
                        gateway_pushed = result.returncode == 0
                        if not gateway_pushed:
                            errors.append(f"Gateway push failed: {result.stderr.decode()}")
            except Exception as e:
                errors.append(f"Token push: {e}")

        if not updated_paths:
            return JSONResponse(status_code=500, content={
                "error": "No key files updated",
                "details": errors
            })

        return JSONResponse(content={
            "status": "reprovisioned",
            "username": username,
            "external_ip": external_ip,
            "updated_files": updated_paths,
            "gateway_pushed": gateway_pushed,
            "warnings": errors if errors else None,
            "updated_at": updated_at
        })

    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


# ─────────────────────────────────────────────
# LOGIN
# ─────────────────────────────────────────────

@app.post("/api/v1/login")
async def login(request: Request):
    try:
        body = await request.json()
        username = body.get("username", "").strip()
        password = body.get("password", "").strip()
        if not username or not password:
            return JSONResponse(status_code=400, content={"error": "username and password required"})

        users_db = os.path.expanduser("~/outpost/4instance/users.db")
        if not os.path.exists(users_db):
            return JSONResponse(status_code=503, content={"error": "Auth database not found — login via Mac mini first"})

        try:
            conn = sqlite3.connect(users_db)
            cursor = conn.cursor()
            cursor.execute("SELECT password FROM users WHERE username = ?", (username,))
            result = cursor.fetchone()
            conn.close()
        except sqlite3.Error as e:
            return JSONResponse(status_code=503, content={"error": f"Database error: {str(e)}"})

        if not result or result[0] != password:
            return JSONResponse(status_code=401, content={"error": "Invalid username or password"})

        current_user_file = os.path.expanduser("~/outpost/tmp/current_user.txt")
        if not os.path.exists(current_user_file):
            return JSONResponse(status_code=403, content={"error": "No active session — log in locally on Mac mini first"})

        with open(current_user_file, "r") as f:
            current_user = f.read().strip()

        if current_user != username:
            return JSONResponse(status_code=403, content={"error": "Active session belongs to a different user"})

        token = generate_token(username)
        print(f"[outpost] Login granted — {username} — token issued")
        return JSONResponse(content={"token": token, "user": username, "status": "granted"})

    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@app.get("/token/{user_id}")
async def get_token(user_id: str):
    token = generate_token(user_id)
    return {"token": token, "user": user_id, "instructions": "Copy the token and paste into Outpost HQ dashboard"}


@app.get("/")
async def root():
    return {"message": "Outpost is live. No external dependencies."}