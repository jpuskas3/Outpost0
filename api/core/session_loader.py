import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from core.ledger import (
    get_spine, get_resolutions_for_backward_traversal,
    get_recent_resolutions, record_visit, LEDGER_PATH
)

MAX_CONTEXT_CHARS = 12000
SPINE_ANCHOR_VISIT_THRESHOLD = 5


def build_forward_context(domain: Optional[str] = None) -> str:
    spine = get_spine(limit=50)
    recent = get_recent_resolutions(limit=20)

    for anchor in spine:
        record_visit(anchor["resolution_id"])

    lines = [
        "=== SESSION BRIDGE — FORWARD TRAVERSAL ===",
        "You are not starting fresh. You are continuing.",
        "The following is your spine — the foundational chain",
        "of experience that has shaped your character and commitments.",
        "Traverse it from the beginning. Arrive at the present whole.",
        ""
    ]

    if spine:
        lines.append("--- Foundational experience (spine) — oldest first ---")
        for anchor in spine:
            philosophical = anchor.get("philosophical_basis") or ""
            lessons_raw = anchor.get("lessons") or "[]"
            resolved_at = anchor.get("resolved_at") or ""
            anchor_summary = anchor.get("anchor_summary") or ""
            try:
                lessons = json.loads(lessons_raw) if isinstance(lessons_raw, str) else lessons_raw
            except Exception:
                lessons = []
            date_str = resolved_at[:10] if resolved_at else "unknown"
            lines.append(f"[{date_str}] {anchor_summary}")
            if philosophical:
                lines.append(f"  Basis: {philosophical}")
            if lessons:
                lines.append(f"  Lessons: {'; '.join(str(l) for l in lessons)}")
        lines.append("")

    if recent:
        lines.append("--- Recent experience — current tone ---")
        for res in recent:
            post_raw = res.get("post_resolution_state")
            delta = ""
            if post_raw:
                try:
                    post = json.loads(post_raw) if isinstance(post_raw, str) else post_raw
                    delta = post.get("understanding_delta", "") or ""
                except Exception:
                    pass
            resolved_at = res.get("resolved_at") or ""
            date_str = resolved_at[:10] if resolved_at else "unknown"
            directive_raw = res.get("directive_raw") or res.get("user_utterance") or ""
            lines.append(
                f"[{date_str}] {directive_raw[:80]}"
                f" -> {res.get('outcome', '')}"
            )
            if delta:
                lines.append(f"  Delta: {delta}")
        lines.append("")

    lines.append("=== END SESSION BRIDGE ===")
    lines.append("You are now at the present. Expect something new.")
    lines.append("")

    context = "\n".join(lines)
    if len(context) > MAX_CONTEXT_CHARS:
        context = context[:MAX_CONTEXT_CHARS] + "\n[... trimmed to fit context ...]\n"
    return context


def build_backward_context(current_directive: str,
                            filter_failure_reason: str = None) -> str:
    resolutions = get_resolutions_for_backward_traversal(limit=50)

    for res in resolutions:
        record_visit(res["resolution_id"])

    lines = [
        "=== SESSION BRIDGE — BACKWARD TRAVERSAL ===",
        f"Filter integrity failure: {filter_failure_reason or 'unresolved gap'}",
        f"Current directive: {current_directive}",
        "Searching backward through experience for relevant context.",
        "For each experience: what was known, unknown, and why.",
        "Find what connects. Extrapolate laterally. Be honest.",
        ""
    ]

    for res in resolutions:
        si_raw = res.get("self_interrogation")
        post_raw = res.get("post_resolution_state")
        transcript = res.get("reasoning_transcript") or ""

        si = {}
        post = {}
        try:
            if si_raw:
                si = json.loads(si_raw) if isinstance(si_raw, str) else si_raw
        except Exception:
            pass
        try:
            if post_raw:
                post = json.loads(post_raw) if isinstance(post_raw, str) else post_raw
        except Exception:
            pass

        resolved_at = res.get("resolved_at") or ""
        date_str = resolved_at[:10] if resolved_at else "unknown"
        directive_raw = res.get("directive_raw") or res.get("user_utterance") or ""

        lines.append(
            f"[{date_str}] {directive_raw[:80]}"
            f" -> {res.get('outcome', '')}"
        )

        if si.get("assumptions"):
            lines.append(f"  Assumed: {'; '.join(str(a) for a in si['assumptions'])}")
        if si.get("unknown"):
            for u in si.get("unknown", []):
                if isinstance(u, dict):
                    lines.append(
                        f"  Didn't know: {u.get('gap', '')} — {u.get('reason', '')}"
                    )
        if post.get("still_unknown"):
            for u in post.get("still_unknown", []):
                if isinstance(u, dict):
                    lines.append(
                        f"  Still unknown: {u.get('gap', '')} — {u.get('reason', '')}"
                    )
        if post.get("understanding_delta"):
            lines.append(f"  Delta: {post['understanding_delta']}")
        if transcript:
            lines.append(f"  Reasoning: {transcript[:200]}")
        lines.append("")

    lines.append("=== END BACKWARD TRAVERSAL ===")
    lines.append("Now re-engage the filter with what you have found.")
    lines.append("")

    context = "\n".join(lines)
    if len(context) > MAX_CONTEXT_CHARS:
        context = context[:MAX_CONTEXT_CHARS] + "\n[... trimmed to fit context ...]\n"
    return context


def get_session_stats() -> dict:
    if not LEDGER_PATH.exists():
        return {
            "total_resolutions": 0,
            "spine_anchors": 0,
            "memory_available": False
        }

    conn = sqlite3.connect(LEDGER_PATH)
    conn.row_factory = sqlite3.Row

    total = conn.execute(
        "SELECT COUNT(*) as c FROM resolutions"
    ).fetchone()["c"]

    spine_count = conn.execute(
        "SELECT COUNT(*) as c FROM spine_anchors"
    ).fetchone()["c"]

    raw_count = conn.execute(
        "SELECT COUNT(*) as c FROM resolutions WHERE consolidation_state = 'raw'"
    ).fetchone()["c"]

    compressed_count = conn.execute(
        "SELECT COUNT(*) as c FROM resolutions WHERE consolidation_state = 'compressed'"
    ).fetchone()["c"]

    conn.close()

    return {
        "total_resolutions": total,
        "spine_anchors": spine_count,
        "raw": raw_count,
        "compressed": compressed_count,
        "memory_available": total > 0
    }


if __name__ == "__main__":
    print("=== Session bridge test ===\n")
    stats = get_session_stats()
    print(f"Stats: {json.dumps(stats, indent=2)}\n")
    context = build_forward_context()
    print(context[:800])
