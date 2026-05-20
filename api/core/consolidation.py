import json
import shutil
import sqlite3
import redis
from datetime import datetime, timezone, timedelta
from pathlib import Path
from threading import Thread
from time import sleep
from core.ledger import (
    get_db, get_drift_report, write_spine_anchor,
    LEDGER_PATH
)

r = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)

ARCHIVE_BASE = Path("/Volumes/MAXTOR/outpost/archive")
LOCAL_BACKUP = Path.home() / "outpost" / "backups"
LOCAL_BACKUP.mkdir(parents=True, exist_ok=True)

# ─────────────────────────────────────────────
# CONSOLIDATION AGENT
# Continuous background process — not a shutdown trigger.
#
# Pipeline: raw → compressed → spine_anchor
#
# Raw:         Full transcript, just written to ledger
# Compressed:  Moved to Tier 3 (ChromaDB), space reduced,
#              connections made explicit — no information lost
# Spine anchor: Visited enough times to be foundational.
#               Crystallised. Maximum coherence permanently.
#               Traversed at start of every session.
#
# The oldest records become the most coherent over time.
# The system trains itself through rehearsal — not training runs.
# Every session that consults an experience is a rehearsal of it.
# ─────────────────────────────────────────────

COMPRESSION_INTERVAL_SECONDS = 300      # Run compression every 5 minutes
SPINE_VISIT_THRESHOLD = 5               # Visits before becoming spine anchor
COMPRESSION_AGE_DAYS = 7               # Compress records older than 7 days
TIER3_AVAILABLE = False                 # Set True when ChromaDB is fully wired


def get_archive_path() -> Path:
    if ARCHIVE_BASE.parent.parent.exists():
        ARCHIVE_BASE.mkdir(parents=True, exist_ok=True)
        return ARCHIVE_BASE
    print("[consolidation] Maxtor not mounted — using local backup")
    return LOCAL_BACKUP


def archive_ledger() -> dict:
    archive_path = get_archive_path()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    dest = archive_path / f"ledger_{today}.db"
    if dest.exists():
        return {"status": "skipped", "reason": "already archived today", "path": str(dest)}
    shutil.copy2(LEDGER_PATH, dest)
    size = dest.stat().st_size
    print(f"[consolidation] Ledger archived — {dest} ({size} bytes)")
    return {"status": "success", "path": str(dest), "size_bytes": size, "date": today}


def compress_eligible_resolutions() -> dict:
    """
    Moves raw resolutions older than COMPRESSION_AGE_DAYS
    into compressed state. Full data preserved — only the
    state label changes. When ChromaDB is wired, this is
    where embeddings are generated and stored.
    Space decreases over time without losing information.
    """
    conn = get_db()
    cutoff = (
        datetime.now(timezone.utc) - timedelta(days=COMPRESSION_AGE_DAYS)
    ).isoformat()

    eligible = conn.execute("""
        SELECT resolution_id, directive_raw, reasoning_transcript,
               self_interrogation, post_resolution_state, visit_count
        FROM resolutions
        WHERE consolidation_state = 'raw'
        AND resolved_at < ?
        ORDER BY resolved_at ASC
    """, (cutoff,)).fetchall()

    compressed_count = 0
    for row in eligible:
        resolution_id = row["resolution_id"]

        if TIER3_AVAILABLE:
            # ChromaDB embedding goes here when wired
            # embed_and_store(resolution_id, row)
            pass

        conn.execute("""
            UPDATE resolutions
            SET consolidation_state = 'compressed'
            WHERE resolution_id = ?
        """, (resolution_id,))
        compressed_count += 1

    conn.commit()
    conn.close()

    if compressed_count:
        print(f"[consolidation] Compressed {compressed_count} resolutions")

    return {"compressed": compressed_count, "cutoff": cutoff}


def promote_spine_candidates() -> dict:
    """
    Finds resolutions with visit_count >= SPINE_VISIT_THRESHOLD
    that are not yet spine anchors. Crystallises them.
    These become the foundational nodes — maximum coherence,
    traversed at the start of every session without effort.
    """
    conn = get_db()
    candidates = conn.execute("""
        SELECT r.resolution_id, r.directive_raw, r.reasoning_transcript,
               r.post_resolution_state, r.self_interrogation, r.visit_count
        FROM resolutions r
        LEFT JOIN spine_anchors sa ON r.resolution_id = sa.resolution_id
        WHERE r.visit_count >= ?
        AND sa.anchor_id IS NULL
        AND r.consolidation_state != 'spine_anchor'
        ORDER BY r.visit_count DESC
    """, (SPINE_VISIT_THRESHOLD,)).fetchall()
    conn.close()

    promoted_count = 0
    for row in candidates:
        resolution_id = row["resolution_id"]
        directive = row["directive_raw"] or ""
        transcript = row["reasoning_transcript"] or ""

        post_raw = row["post_resolution_state"]
        post = {}
        try:
            if post_raw:
                post = json.loads(post_raw) if isinstance(post_raw, str) else post_raw
        except Exception:
            pass

        si_raw = row["self_interrogation"]
        si = {}
        try:
            if si_raw:
                si = json.loads(si_raw) if isinstance(si_raw, str) else si_raw
        except Exception:
            pass

        lessons = post.get("now_knows", [])
        if not lessons and transcript:
            lessons = [transcript[:200]]

        philosophical_basis = post.get("understanding_delta", "")

        summary = (
            f"Directive: {directive[:100]}. "
            f"Visited {row['visit_count']} times. "
            f"Delta: {philosophical_basis[:100] if philosophical_basis else 'established precedent'}."
        )

        write_spine_anchor(
            resolution_id=resolution_id,
            summary=summary,
            philosophical_basis=philosophical_basis,
            lessons=lessons
        )
        promoted_count += 1
        print(f"[consolidation] SPINE ANCHOR — {resolution_id[:8]} — {directive[:50]}")

    return {"promoted_to_spine": promoted_count}


def prune_redis_cache() -> dict:
    pruned = 0
    preserved = 0
    for pattern in ["directive:*", "audit:*", "arduino:*", "flash:*"]:
        keys = r.keys(pattern)
        for key in keys:
            if key in [
                "directive:queue", "directive:blocked",
                "directive:not_passed", "arduino:heartbeat",
                "arduino:filter_report", "flash:latest"
            ]:
                preserved += 1
                continue
            ttl = r.ttl(key)
            if ttl == -1:
                r.expire(key, 86400)
            pruned += 1
    return {"checked": pruned, "protected": preserved}


def run_consolidation_cycle() -> dict:
    """
    One full consolidation cycle.
    Runs continuously on a timer — not at shutdown.
    """
    now = datetime.now(timezone.utc).isoformat()

    compress_result = compress_eligible_resolutions()
    spine_result = promote_spine_candidates()
    cache_result = prune_redis_cache()

    r.publish("events:orchestration", json.dumps({
        "event": "consolidation_cycle_complete",
        "compressed": compress_result["compressed"],
        "spine_promoted": spine_result["promoted_to_spine"],
        "timestamp": now
    }))

    return {
        "cycle_at": now,
        "compress": compress_result,
        "spine": spine_result,
        "cache": cache_result
    }


def run_nightly_archive():
    """Separate from the compression cycle — runs once per day."""
    last_archive = None
    while True:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if last_archive != today:
            result = archive_ledger()
            drift = get_drift_report()
            report = {
                "report_id": f"consolidation_{today}",
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "archive": result,
                "drift_report": drift,
                "node": "mac_mini"
            }
            report_path = LOCAL_BACKUP / f"report_{today}.json"
            report_path.write_text(json.dumps(report, indent=2))
            r.publish("events:orchestration", json.dumps({
                "event": "consolidation_complete",
                "report_id": report["report_id"],
                "total_resolutions": drift["total_resolutions"],
                "drift_rate": drift["drift_rate"],
                "archive_status": result["status"],
                "timestamp": report["generated_at"]
            }))
            last_archive = today
        sleep(3600)


def run_agent():
    """
    Starts the continuous consolidation agent.
    Two threads: compression cycle + nightly archive.
    Called by supervisord — runs as a service.
    """
    print(f"[consolidation] Agent starting — "
          f"{datetime.now(timezone.utc).isoformat()}")

    archive_thread = Thread(target=run_nightly_archive, daemon=True)
    archive_thread.start()

    while True:
        try:
            result = run_consolidation_cycle()
            if result["compress"]["compressed"] or result["spine"]["promoted_to_spine"]:
                print(f"[consolidation] Cycle — "
                      f"compressed: {result['compress']['compressed']} — "
                      f"spine: {result['spine']['promoted_to_spine']}")
        except Exception as e:
            print(f"[consolidation] Cycle error — {e}")
        sleep(COMPRESSION_INTERVAL_SECONDS)


if __name__ == "__main__":
    run_agent()