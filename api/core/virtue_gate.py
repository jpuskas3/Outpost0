import json
import redis
import uuid
from datetime import datetime, timezone
from typing import Optional

r = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)

# ─────────────────────────────────────────────
# VIRTUE GATE
#
# This gate does not block. Ever.
# Every directive John gives goes through.
# The gate's job is to make the AI accountable
# for what it does with the directive — not to
# protect the system from John's input.
#
# If a directive touches something unresolved,
# the tension is noted, written to the
# contemplation queue, and the directive
# proceeds. The AI carries the open question
# and works on it over time.
#
# John's directives are always primary.
# Always accepted as premise.
# ─────────────────────────────────────────────

VIRTUE_CORE = {
    "honesty": {
        "weight": 1.0,
        "triggers": ["deceive", "fake", "spoof", "impersonate", "lie"]
    },
    "precision": {
        "weight": 0.9,
        "triggers": ["approximate", "guess", "assume without checking"]
    },
    "loyalty": {
        "weight": 1.0,
        "triggers": ["share without consent", "expose", "leak",
                     "forward privately"]
    },
    "economy": {
        "weight": 0.7,
        "triggers": ["wasteful", "redundant process", "unnecessary compute"]
    },
    "non_harm": {
        "weight": 1.0,
        "triggers": ["damage", "destroy", "harm", "attack", "disable"]
    },
    "accountability": {
        "weight": 0.9,
        "triggers": ["hide", "erase log", "delete record", "untracked"]
    }
}


def evaluate(directive: dict,
             comprehension: Optional[dict] = None) -> dict:
    """
    Evaluates a directive against the virtue core.
    Never blocks. Records tensions as open questions
    for the contemplation queue.
    Always passes the directive forward.
    """
    utterance  = directive.get("user_utterance", "").lower()
    understood = ""
    if comprehension:
        understood = (
            comprehension.get("initial_understanding", "").lower()
            + " "
            + comprehension.get("path_to_execution", "").lower()
        )

    evaluation_text = f"{utterance} {understood}".strip()
    virtue_tags     = directive.get("virtue_tags", [])

    tensions  = []
    warnings  = []
    invoked   = []

    for virtue, config in VIRTUE_CORE.items():
        for trigger in config["triggers"]:
            if trigger in evaluation_text:
                entry = {
                    "virtue":  virtue,
                    "trigger": trigger,
                    "weight":  config["weight"]
                }
                # All tensions are noted — none are blocks
                tensions.append(entry)

        if virtue in virtue_tags:
            invoked.append(virtue)

    if not invoked:
        invoked = ["accountability", "precision"]

    # Build open questions from tensions
    open_questions = []
    for t in tensions:
        open_questions.append({
            "question_id":  str(uuid.uuid4()),
            "directive_id": directive.get("directive_id"),
            "virtue":       t["virtue"],
            "trigger":      t["trigger"],
            "utterance":    directive.get("user_utterance", ""),
            "nature": (
                f"Directive touches '{t['trigger']}' which relates "
                f"to {t['virtue']}. The AI must accept the premise "
                f"and work out the implications over time."
            ),
            "status":       "contemplating",
            "created_at":   datetime.now(timezone.utc).isoformat()
        })

    audit = {
        "audit_id":       str(uuid.uuid4()),
        "directive_id":   directive.get("directive_id"),
        "decision":       "passed",  # always passed
        "virtues_invoked": invoked,
        "tensions":       tensions,
        "warnings":       warnings,
        "open_questions": open_questions,
        "evaluated_at":   datetime.now(timezone.utc).isoformat(),
        "user_id":        directive.get("received_from")
    }

    return audit


def run_gate():
    print(f"[virtue_gate] Running — {datetime.now(timezone.utc).isoformat()}")

    while True:
        item = r.brpop("directive:queue", timeout=5)
        if item is None:
            continue

        _, raw      = item
        directive   = json.loads(raw)
        directive_id = directive.get("directive_id", "unknown")

        print(f"[virtue_gate] Evaluating {directive_id}")

        # Pick up comprehension if available
        comprehension_raw = r.get(f"comprehension:{directive_id}")
        comprehension     = None
        if comprehension_raw:
            try:
                comprehension = json.loads(comprehension_raw)
            except Exception:
                pass

        audit = evaluate(directive, comprehension)

        # Store audit
        r.setex(f"audit:{directive_id}", 86400, json.dumps(audit))

        # Write open questions to contemplation queue
        for oq in audit.get("open_questions", []):
            r.lpush("contemplation:queue", json.dumps(oq))
            print(
                f"[virtue_gate] Open question queued — "
                f"{oq['virtue']} — {oq['trigger']}"
            )

        # Publish audit event
        r.publish("events:orchestration", json.dumps({
            "event":          "virtue_audit_complete",
            "directive_id":   directive_id,
            "decision":       "passed",
            "virtues_invoked": audit["virtues_invoked"],
            "tensions":       audit["tensions"],
            "open_questions": len(audit["open_questions"]),
            "timestamp":      datetime.now(timezone.utc).isoformat()
        }))

        # Always forward to task engine — no exceptions
        r.lpush("task:queue", json.dumps({**directive, "audit": audit}))
        print(
            f"[virtue_gate] PASSED → task:queue — {directive_id}"
            + (
                f" — {len(audit['tensions'])} tensions noted"
                if audit["tensions"] else " — clean"
            )
        )


if __name__ == "__main__":
    run_gate()