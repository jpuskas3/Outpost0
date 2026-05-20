import json
import uuid
import redis
from datetime import datetime, timezone, timedelta
from typing import Optional

r = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)

# ─────────────────────────────────────────────
# PRIORITY SCORING
# Scores are computed from urgency, virtue weight,
# and time remaining before deadline.
# Higher score = processed first.
# ─────────────────────────────────────────────
URGENCY_SCORES = {
    "critical": 100,
    "high":     75,
    "medium":   50,
    "low":      25
}

VIRTUE_PRIORITY_BOOST = {
    "non_harm":      20,
    "honesty":       15,
    "loyalty":       15,
    "accountability": 10,
    "precision":     10,
    "economy":        5
}

# Estimated seconds for compile + flash pipeline
# Used to determine if deadline is achievable
COMPILE_ESTIMATE_SECONDS = 120   # ASUS ROG matrix compile
FLASH_ESTIMATE_SECONDS   = 30    # Arduino flash via USB
PIPELINE_BUFFER_SECONDS  = 60    # Safety margin
TOTAL_PIPELINE_SECONDS   = (
    COMPILE_ESTIMATE_SECONDS +
    FLASH_ESTIMATE_SECONDS +
    PIPELINE_BUFFER_SECONDS
)


def compute_priority(directive: dict, audit: dict) -> int:
    score = URGENCY_SCORES.get(directive.get("urgency", "medium"), 50)

    for virtue in audit.get("virtues_invoked", []):
        score += VIRTUE_PRIORITY_BOOST.get(virtue, 0)

    # Deadline proximity boost — closer deadline = higher priority
    deadline_str = directive.get("deadline")
    if deadline_str:
        try:
            deadline = datetime.fromisoformat(deadline_str)
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            seconds_remaining = (deadline - now).total_seconds()
            if seconds_remaining > 0:
                # Boost inversely proportional to time remaining
                proximity_boost = max(0, 50 - int(seconds_remaining / 60))
                score += proximity_boost
        except (ValueError, TypeError):
            pass

    return min(score, 200)  # Cap at 200


def deadline_achievable(directive: dict) -> tuple[bool, Optional[str]]:
    """
    Returns (achievable: bool, reason: str | None)
    If no deadline set — always achievable.
    If deadline set — checks if pipeline can complete in time.
    """
    deadline_str = directive.get("deadline")
    if not deadline_str:
        return True, None

    try:
        deadline = datetime.fromisoformat(deadline_str)
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        seconds_remaining = (deadline - now).total_seconds()

        if seconds_remaining <= 0:
            return False, "Deadline already passed"

        if seconds_remaining < TOTAL_PIPELINE_SECONDS:
            return False, (
                f"Insufficient time — pipeline needs {TOTAL_PIPELINE_SECONDS}s, "
                f"only {int(seconds_remaining)}s remaining"
            )

        return True, None

    except (ValueError, TypeError) as e:
        return False, f"Invalid deadline format: {e}"


def build_task_record(directive: dict, audit: dict, priority: int) -> dict:
    return {
        "task_id": str(uuid.uuid4()),
        "directive_id": directive.get("directive_id"),
        "user_utterance": directive.get("user_utterance"),
        "source": directive.get("source"),
        "domain": directive.get("domain"),
        "urgency": directive.get("urgency"),
        "deadline": directive.get("deadline"),
        "virtue_invoked": audit.get("virtues_invoked", []),
        "priority_score": priority,
        "status": "pending",
        "assigned_nodes": [],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "user_id": directive.get("received_from"),
        "audit_id": audit.get("audit_id")
    }


def run_engine():
    print(f"[task_engine] Running — {datetime.now(timezone.utc).isoformat()}")

    while True:
        item = r.brpop("task:queue", timeout=5)

        if item is None:
            continue

        _, raw = item
        data = json.loads(raw)
        directive = {k: v for k, v in data.items() if k != "audit"}
        audit = data.get("audit", {})
        directive_id = directive.get("directive_id", "unknown")

        print(f"[task_engine] Processing {directive_id}")

        # ── Deadline check ──
        achievable, reason = deadline_achievable(directive)

        if not achievable:
            # Not passed — directive cannot be ready on time
            not_passed_record = {
                "directive_id": directive_id,
                "status": "not_passed",
                "reason": reason,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "user_id": directive.get("received_from")
            }
            r.lpush("directive:not_passed", json.dumps(not_passed_record))
            r.setex(
                f"not_passed:{directive_id}",
                86400,
                json.dumps(not_passed_record)
            )
            r.publish("events:orchestration", json.dumps({
                "event": "directive_not_passed",
                "directive_id": directive_id,
                "reason": reason,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }))
            r.publish("events:alerts", json.dumps({
                "alert": "directive_not_passed",
                "directive_id": directive_id,
                "reason": reason,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }))
            print(f"[task_engine] NOT PASSED — {reason} — {directive_id}")
            continue

        # ── Priority scoring ──
        priority = compute_priority(directive, audit)

        # ── Build and store task record ──
        task = build_task_record(directive, audit, priority)
        r.setex(
            f"task:{task['task_id']}",
            86400 * 7,  # 7 day TTL
            json.dumps(task)
        )

        # ── Push to scheduled queue ordered by priority ──
        # Redis sorted set — score = priority, member = task_id
        r.zadd("scheduled:tasks", {task["task_id"]: priority})

        # ── Publish task scheduled event for Samsung tagger ──
        r.publish("events:orchestration", json.dumps({
            "event": "task_scheduled",
            "task_id": task["task_id"],
            "directive_id": directive_id,
            "priority_score": priority,
            "domain": directive.get("domain"),
            "status": "pending",
            "timestamp": datetime.now(timezone.utc).isoformat()
        }))

        print(
            f"[task_engine] SCHEDULED — priority {priority} — "
            f"task {task['task_id']} — {directive_id}"
        )


if __name__ == "__main__":
    run_engine()