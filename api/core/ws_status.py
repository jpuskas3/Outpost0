import json
import asyncio
import redis.asyncio as aioredis
from datetime import datetime, timezone
from fastapi import WebSocket, WebSocketDisconnect
from core.ledger import get_recent_resolutions, get_drift_report
from core.serial_listener import check_heartbeat, get_filter_report
from core.session_loader import get_session_stats


class ConnectionManager:
    def __init__(self):
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.append(ws)
        print(f"[ws] Client connected — {len(self.active)} active")

    def disconnect(self, ws: WebSocket):
        if ws in self.active:
            self.active.remove(ws)
        print(f"[ws] Client disconnected — {len(self.active)} active")

    async def broadcast(self, message: dict):
        disconnected = []
        for ws in self.active:
            try:
                await ws.send_json(message)
            except Exception:
                disconnected.append(ws)
        for ws in disconnected:
            self.disconnect(ws)


manager = ConnectionManager()


async def get_system_snapshot() -> dict:
    r = aioredis.Redis(host="localhost", port=6379, db=0,
                       decode_responses=True)
    try:
        queue_depth        = await r.llen("directive:queue")
        task_depth         = await r.zcard("scheduled:tasks")
        blocked_depth      = await r.llen("directive:blocked")
        not_passed_depth   = await r.llen("directive:not_passed")
        rehearsal_state_raw = await r.get("rehearsal:state")

        # Pull blocked directives in full for dashboard display
        blocked_raw = await r.lrange("directive:blocked", 0, 9)
        blocked_items = []
        for item in blocked_raw:
            try:
                blocked_items.append(json.loads(item))
            except Exception:
                pass

        # Pull active execution state
        active_task_raw = await r.get("execution:active_task")
        active_task = None
        if active_task_raw:
            try:
                active_task = json.loads(active_task_raw)
            except Exception:
                pass

        # Pull last error per service
        service_errors = {}
        for svc in ["outpost_api", "execution_engine", "virtue_gate",
                    "task_engine", "serial_listener", "rog_wake"]:
            err = await r.get(f"service:error:{svc}")
            if err:
                service_errors[svc] = err

    finally:
        await r.aclose()

    rehearsal_state = {}
    if rehearsal_state_raw:
        try:
            rehearsal_state = json.loads(rehearsal_state_raw)
        except Exception:
            pass

    arduino_heartbeat = check_heartbeat()
    filter_report     = get_filter_report()
    session_stats     = get_session_stats()

    # Pull full resolution records for drill-down
    recent = get_recent_resolutions(10)

    return {
        "type": "system_snapshot",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "queues": {
            "directive_queue": queue_depth,
            "scheduled_tasks": task_depth,
            "blocked": blocked_depth,
            "not_passed": not_passed_depth
        },
        "blocked_items": blocked_items,
        "active_task": active_task,
        "service_errors": service_errors,
        "arduino": arduino_heartbeat,
        "filter": filter_report,
        "memory": session_stats,
        "rehearsal": rehearsal_state,
        "ledger": {
            "recent_resolutions": recent,
            "drift_report": get_drift_report()
        },
        "node": "mac_mini",
        "status": "sovereign"
    }


async def subscribe_and_broadcast():
    """
    Polling-based pub/sub bridge — no async generator.
    Do not change this to an async generator.
    aclose() conflict is real and solved by this approach.
    Subscribed to all channels including events:reasoning.
    """
    print("[ws] Subscribed to all channels")
    while True:
        r = aioredis.Redis(host="localhost", port=6379, db=0,
                           decode_responses=True)
        pubsub = r.pubsub()
        try:
            await pubsub.subscribe(
                "events:orchestration",
                "events:alerts",
                "events:response",
                "events:reasoning",
                "events:filter_failure",
                "events:abort"
            )
            while True:
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=1.0
                )
                if message and message["type"] == "message":
                    try:
                        data = json.loads(message["data"])
                        data["channel"] = message["channel"]
                        await manager.broadcast(data)
                    except Exception:
                        pass
                await asyncio.sleep(0.05)
        except Exception as e:
            print(f"[ws] PubSub error — reconnecting: {e}")
            await asyncio.sleep(2)
        finally:
            try:
                await pubsub.unsubscribe()
                await r.aclose()
            except Exception:
                pass


async def periodic_snapshot(interval: int = 30):
    while True:
        await asyncio.sleep(interval)
        if manager.active:
            try:
                snapshot = await get_system_snapshot()
                await manager.broadcast(snapshot)
            except Exception as e:
                print(f"[ws] Snapshot error: {e}")


async def ws_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        snapshot = await get_system_snapshot()
        await websocket.send_json(snapshot)
        while True:
            try:
                data = await asyncio.wait_for(
                    websocket.receive_text(),
                    timeout=30.0
                )
                if data == "ping":
                    await websocket.send_json({
                        "type": "pong",
                        "event": "pong",
                        "timestamp": datetime.now(timezone.utc).isoformat()
                    })
            except asyncio.TimeoutError:
                await websocket.send_json({
                    "type": "keepalive",
                    "event": "keepalive",
                    "timestamp": datetime.now(timezone.utc).isoformat()
                })
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        print(f"[ws] Endpoint error: {e}")
        manager.disconnect(websocket)