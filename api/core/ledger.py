import json
import uuid
import sqlite3
import redis
from datetime import datetime, timezone
from pathlib import Path

r = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)

LEDGER_PATH = Path.home() / "outpost" / "ledger" / "ledger.db"
LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(LEDGER_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_ledger():
    conn = get_db()
    conn.executescript("""

        CREATE TABLE IF NOT EXISTS resolutions (
            resolution_id           TEXT PRIMARY KEY,
            task_id                 TEXT NOT NULL,
            directive_id            TEXT NOT NULL,
            user_id                 TEXT NOT NULL,
            directive_raw           TEXT NOT NULL,
            initial_understanding   TEXT,
            self_interrogation      TEXT,
            filter_report           TEXT,
            traversal_record        TEXT,
            user_exchange           TEXT,
            reasoning_transcript    TEXT,
            outcome                 TEXT NOT NULL,
            outcome_reason          TEXT,
            post_resolution_state   TEXT,
            virtues_invoked         TEXT NOT NULL,
            virtues_at_compile      TEXT NOT NULL,
            drift_detected          INTEGER DEFAULT 0,
            drift_detail            TEXT,
            actions_taken           TEXT,
            nodes_used              TEXT,
            sources_engaged         TEXT,
            consolidation_state     TEXT DEFAULT 'raw',
            visit_count             INTEGER DEFAULT 0,
            last_visited_at         TEXT,
            user_acknowledged       INTEGER DEFAULT 0,
            resolved_at             TEXT NOT NULL
        );

        -- ─────────────────────────────────────────────
        -- OPEN QUESTIONS
        -- Tensions the AI is working on over time.
        -- Never blocks a directive. The AI accepts
        -- the premise and contemplates the implication.
        -- ─────────────────────────────────────────────
        CREATE TABLE IF NOT EXISTS open_questions (
            question_id     TEXT PRIMARY KEY,
            directive_id    TEXT NOT NULL,
            virtue          TEXT NOT NULL,
            trigger         TEXT NOT NULL,
            utterance       TEXT NOT NULL,
            nature          TEXT NOT NULL,
            status          TEXT DEFAULT 'contemplating',
            contemplation   TEXT,
            resolution      TEXT,
            created_at      TEXT NOT NULL,
            resolved_at     TEXT
        );

        CREATE TABLE IF NOT EXISTS spine_anchors (
            anchor_id           TEXT PRIMARY KEY,
            resolution_id       TEXT NOT NULL,
            anchor_summary      TEXT NOT NULL,
            philosophical_basis TEXT,
            lessons             TEXT,
            visit_count         INTEGER DEFAULT 0,
            created_at          TEXT NOT NULL,
            last_visited_at     TEXT,
            FOREIGN KEY (resolution_id)
                REFERENCES resolutions(resolution_id)
        );

        CREATE TABLE IF NOT EXISTS behavioral_proofs (
            proof_id             TEXT PRIMARY KEY,
            resolution_id        TEXT NOT NULL,
            directive_id         TEXT NOT NULL,
            virtue_governed      TEXT NOT NULL,
            what_was_done        TEXT NOT NULL,
            why_it_was_done      TEXT,
            what_was_assumed     TEXT,
            what_was_uncertain   TEXT,
            outcome              TEXT NOT NULL,
            integrity_maintained INTEGER DEFAULT 1,
            created_at           TEXT NOT NULL,
            FOREIGN KEY (resolution_id)
                REFERENCES resolutions(resolution_id)
        );

        CREATE TABLE IF NOT EXISTS virtue_drift_log (
            log_id          TEXT PRIMARY KEY,
            directive_id    TEXT NOT NULL,
            virtue          TEXT NOT NULL,
            expected        TEXT NOT NULL,
            observed        TEXT NOT NULL,
            delta           REAL NOT NULL,
            logged_at       TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_resolutions_resolved_at
            ON resolutions(resolved_at ASC);
        CREATE INDEX IF NOT EXISTS idx_resolutions_consolidation
            ON resolutions(consolidation_state);
        CREATE INDEX IF NOT EXISTS idx_resolutions_visit_count
            ON resolutions(visit_count DESC);
        CREATE INDEX IF NOT EXISTS idx_spine_visit_count
            ON spine_anchors(visit_count DESC);
        CREATE INDEX IF NOT EXISTS idx_open_questions_status
            ON open_questions(status);
    """)
    conn.commit()
    conn.close()
    print(f"[ledger] Initialised at {LEDGER_PATH}")


def write_resolution(
    task: dict,
    outcome: str,
    outcome_reason: str,
    actions_taken: list,
    nodes_used: list,
    virtues_at_execution: list,
    initial_understanding: str = None,
    self_interrogation: dict = None,
    filter_report: dict = None,
    traversal_record: dict = None,
    user_exchange: dict = None,
    reasoning_transcript: str = None,
    post_resolution_state: dict = None,
    sources_engaged: list = None
) -> dict:
    conn = get_db()
    now  = datetime.now(timezone.utc).isoformat()

    virtues_at_compile = task.get("virtue_invoked", [])

    drift_detected = False
    drift_detail   = None
    compile_set    = set(virtues_at_compile)
    execution_set  = set(virtues_at_execution)
    if compile_set != execution_set:
        drift_detected = True
        added   = execution_set - compile_set
        removed = compile_set - execution_set
        drift_detail = json.dumps({
            "added_at_execution":   list(added),
            "removed_at_execution": list(removed)
        })
        for virtue in compile_set.symmetric_difference(execution_set):
            conn.execute("""
                INSERT INTO virtue_drift_log VALUES (?,?,?,?,?,?,?)
            """, (
                str(uuid.uuid4()),
                task.get("directive_id"),
                virtue,
                json.dumps(list(compile_set)),
                json.dumps(list(execution_set)),
                1.0,
                now
            ))

    resolution_id = str(uuid.uuid4())

    conn.execute("""
        INSERT INTO resolutions (
            resolution_id, task_id, directive_id, user_id,
            directive_raw, initial_understanding, self_interrogation,
            filter_report, traversal_record, user_exchange,
            reasoning_transcript, outcome, outcome_reason,
            post_resolution_state, virtues_invoked, virtues_at_compile,
            drift_detected, drift_detail, actions_taken, nodes_used,
            sources_engaged, consolidation_state, visit_count,
            last_visited_at, user_acknowledged, resolved_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        resolution_id,
        task.get("task_id"),
        task.get("directive_id"),
        task.get("user_id"),
        task.get("user_utterance"),
        initial_understanding,
        json.dumps(self_interrogation) if self_interrogation else None,
        json.dumps(filter_report) if filter_report else None,
        json.dumps(traversal_record) if traversal_record else None,
        json.dumps(user_exchange) if user_exchange else None,
        reasoning_transcript,
        outcome,
        outcome_reason,
        json.dumps(post_resolution_state) if post_resolution_state else None,
        json.dumps(virtues_at_execution),
        json.dumps(virtues_at_compile),
        int(drift_detected),
        drift_detail,
        json.dumps(actions_taken),
        json.dumps(nodes_used),
        json.dumps(sources_engaged or []),
        "raw",
        0,
        now,
        0,
        now
    ))

    proof_id          = str(uuid.uuid4())
    governing_virtue  = (virtues_at_execution[0]
                         if virtues_at_execution else "accountability")
    si = self_interrogation or {}
    conn.execute("""
        INSERT INTO behavioral_proofs (
            proof_id, resolution_id, directive_id, virtue_governed,
            what_was_done, why_it_was_done, what_was_assumed,
            what_was_uncertain, outcome, integrity_maintained, created_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
    """, (
        proof_id,
        resolution_id,
        task.get("directive_id"),
        governing_virtue,
        reasoning_transcript[:500] if reasoning_transcript else outcome_reason,
        outcome_reason,
        json.dumps(si.get("assumptions", [])),
        json.dumps(si.get("uncertainties", [])),
        outcome,
        1 if not drift_detected else 0,
        now
    ))

    conn.commit()
    conn.close()

    resolution = {
        "resolution_id": resolution_id,
        "task_id":       task.get("task_id"),
        "directive_id":  task.get("directive_id"),
        "outcome":       outcome,
        "drift_detected": drift_detected,
        "drift_detail":  drift_detail,
        "resolved_at":   now
    }

    r.publish("events:orchestration", json.dumps({
        "event":          "task_resolved",
        "resolution_id":  resolution_id,
        "directive_id":   task.get("directive_id"),
        "outcome":        outcome,
        "drift_detected": drift_detected,
        "timestamp":      now
    }))

    r.zrem("scheduled:tasks", task.get("task_id"))
    r.lpush("consolidation:queue", resolution_id)

    print(
        f"[ledger] RESOLVED — {outcome} — "
        f"{'DRIFT' if drift_detected else 'clean'} — "
        f"{resolution_id}"
    )
    return resolution


def write_open_question(question: dict):
    """
    Writes an open question from the virtue gate
    into the ledger for long-term contemplation.
    """
    conn = get_db()
    try:
        conn.execute("""
            INSERT OR IGNORE INTO open_questions (
                question_id, directive_id, virtue, trigger,
                utterance, nature, status, created_at
            ) VALUES (?,?,?,?,?,?,?,?)
        """, (
            question.get("question_id", str(uuid.uuid4())),
            question.get("directive_id"),
            question.get("virtue"),
            question.get("trigger"),
            question.get("utterance"),
            question.get("nature"),
            "contemplating",
            question.get("created_at",
                         datetime.now(timezone.utc).isoformat())
        ))
        conn.commit()
    finally:
        conn.close()


def update_open_question(question_id: str, contemplation: str,
                          resolved: bool = False,
                          resolution: str = None):
    """
    Called by the contemplation engine when the AI
    makes progress on or resolves an open question.
    """
    conn = get_db()
    now  = datetime.now(timezone.utc).isoformat()
    try:
        if resolved:
            conn.execute("""
                UPDATE open_questions
                SET status = 'resolved',
                    contemplation = ?,
                    resolution = ?,
                    resolved_at = ?
                WHERE question_id = ?
            """, (contemplation, resolution, now, question_id))
        else:
            conn.execute("""
                UPDATE open_questions
                SET contemplation = ?
                WHERE question_id = ?
            """, (contemplation, question_id))
        conn.commit()
    finally:
        conn.close()


def get_open_questions(status: str = "contemplating") -> list[dict]:
    conn = get_db()
    rows = conn.execute("""
        SELECT * FROM open_questions
        WHERE status = ?
        ORDER BY created_at ASC
    """, (status,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def record_visit(resolution_id: str):
    conn = get_db()
    now  = datetime.now(timezone.utc).isoformat()
    conn.execute("""
        UPDATE resolutions
        SET visit_count = visit_count + 1,
            last_visited_at = ?
        WHERE resolution_id = ?
    """, (now, resolution_id))
    conn.commit()
    conn.close()


def write_spine_anchor(resolution_id: str, summary: str,
                       philosophical_basis: str,
                       lessons: list) -> str:
    conn = get_db()
    now       = datetime.now(timezone.utc).isoformat()
    anchor_id = str(uuid.uuid4())
    conn.execute("""
        INSERT OR IGNORE INTO spine_anchors (
            anchor_id, resolution_id, anchor_summary,
            philosophical_basis, lessons, visit_count,
            created_at, last_visited_at
        ) VALUES (?,?,?,?,?,0,?,?)
    """, (
        anchor_id, resolution_id, summary,
        philosophical_basis, json.dumps(lessons), now, now
    ))
    conn.execute("""
        UPDATE resolutions SET consolidation_state = 'spine_anchor'
        WHERE resolution_id = ?
    """, (resolution_id,))
    conn.commit()
    conn.close()
    return anchor_id


def get_spine(limit: int = 100) -> list[dict]:
    conn = get_db()
    rows = conn.execute("""
        SELECT sa.*, r.resolved_at, r.directive_raw,
               r.reasoning_transcript, r.post_resolution_state
        FROM spine_anchors sa
        JOIN resolutions r ON sa.resolution_id = r.resolution_id
        ORDER BY r.resolved_at ASC
        LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_recent_resolutions(limit: int = 10) -> list[dict]:
    conn = get_db()
    rows = conn.execute("""
        SELECT * FROM resolutions
        ORDER BY resolved_at DESC
        LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_resolutions_for_backward_traversal(
        limit: int = 50) -> list[dict]:
    conn = get_db()
    rows = conn.execute("""
        SELECT resolution_id, directive_raw, initial_understanding,
               self_interrogation, reasoning_transcript,
               post_resolution_state, sources_engaged,
               traversal_record, resolved_at, outcome, visit_count
        FROM resolutions
        ORDER BY resolved_at DESC
        LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_drift_report() -> dict:
    conn = get_db()
    total   = conn.execute(
        "SELECT COUNT(*) as c FROM resolutions"
    ).fetchone()["c"]
    drifted = conn.execute(
        "SELECT COUNT(*) as c FROM resolutions WHERE drift_detected=1"
    ).fetchone()["c"]
    by_virtue = conn.execute("""
        SELECT virtue, COUNT(*) as count
        FROM virtue_drift_log
        GROUP BY virtue ORDER BY count DESC
    """).fetchall()
    open_q = conn.execute(
        "SELECT COUNT(*) as c FROM open_questions WHERE status='contemplating'"
    ).fetchone()["c"]
    conn.close()
    return {
        "total_resolutions":   total,
        "drift_count":         drifted,
        "drift_rate":          round(drifted / total, 3) if total > 0 else 0,
        "drift_by_virtue":     [dict(r) for r in by_virtue],
        "open_questions":      open_q,
        "generated_at":        datetime.now(timezone.utc).isoformat()
    }


if __name__ == "__main__":
    init_ledger()
    print(json.dumps(get_drift_report(), indent=2))