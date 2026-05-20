import json
import uuid
import redis
import requests
from bs4 import BeautifulSoup
from datetime import datetime, timezone
from time import sleep
from core.ledger import write_resolution
from core.session_loader import build_forward_context, build_backward_context
from core.serial_listener import get_filter_report

r = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "mistral"
SEARCH_URL = "https://html.duckduckgo.com/html/"
MAX_SEARCH_RESULTS = 5
MAX_CONTENT_CHARS = 8000


# ─────────────────────────────────────────────
# THOUGHT BROADCASTER
# Every meaningful state transition published
# to events:reasoning for live dashboard feed.
# Also published to events:response so the
# question box routing works correctly.
# ─────────────────────────────────────────────

def thought(event: str, directive_id: str, task_id: str, **kwargs):
    payload = json.dumps({
        "event": event,
        "directive_id": directive_id,
        "task_id": task_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **kwargs
    })
    r.publish("events:reasoning", payload)
    # Mirror clarification events to response channel
    # so dashboard question box triggers correctly
    if event in ("clarification_needed", "clarification_received"):
        r.publish("events:response", payload)


def is_aborted(directive_id: str) -> bool:
    """
    Checks Redis for an abort signal on this directive.
    Called at every stage transition.
    If found: cleans up and returns True.
    """
    return r.exists(f"directive:abort:{directive_id}") > 0


def check_injection(directive_id: str, session_context: str) -> str:
    """
    Non-blocking check for context injection at any stage.
    Returns updated session_context if injection found,
    original context if not.
    """
    injected = r.get(f"clarification:answer:{directive_id}")
    if injected:
        r.delete(f"clarification:answer:{directive_id}")
        thought("clarification_received", directive_id, "",
                message=f"Context received — recalibrating: {injected[:80]}")
        r.publish("events:response", json.dumps({
            "event": "clarification_received",
            "directive_id": directive_id,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }))
        return session_context + f"\nContext injection: {injected}\n"
    return session_context


def ollama_generate(prompt: str, stream_callback=None,
                    directive_id: str = "") -> str:
    try:
        res = requests.post(
            OLLAMA_URL,
            json={
                "model": OLLAMA_MODEL,
                "prompt": prompt,
                "stream": stream_callback is not None
            },
            stream=stream_callback is not None,
            timeout=120
        )
        if stream_callback:
            full = ""
            for line in res.iter_lines():
                # Check abort on every token
                if directive_id and is_aborted(directive_id):
                    return full + "[aborted]"
                if line:
                    chunk = json.loads(line)
                    token = chunk.get("response", "")
                    full += token
                    stream_callback(token)
                    if chunk.get("done"):
                        break
            return full
        else:
            return res.json().get("response", "")
    except Exception as e:
        return f"[ollama error: {e}]"


def search(query: str) -> list[dict]:
    try:
        headers = {"User-Agent": "Mozilla/5.0 (compatible; Outpost/0.1)"}
        res = requests.post(
            SEARCH_URL,
            data={"q": query, "b": ""},
            headers=headers,
            timeout=10
        )
        soup = BeautifulSoup(res.text, "html.parser")
        results = []
        for r_tag in soup.select(".result")[:MAX_SEARCH_RESULTS]:
            title_tag = r_tag.select_one(".result__title")
            url_tag   = r_tag.select_one(".result__url")
            snip_tag  = r_tag.select_one(".result__snippet")
            if title_tag and snip_tag:
                results.append({
                    "title":   title_tag.get_text(strip=True),
                    "url":     url_tag.get_text(strip=True) if url_tag else "",
                    "snippet": snip_tag.get_text(strip=True)
                })
        return results
    except Exception as e:
        print(f"[execution] Search error: {e}")
        return []


def fetch_page(url: str) -> str:
    try:
        if not url.startswith("http"):
            url = "https://" + url
        headers = {"User-Agent": "Mozilla/5.0 (compatible; Outpost/0.1)"}
        res = requests.get(url, headers=headers, timeout=8)
        soup = BeautifulSoup(res.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()
        text = soup.get_text(separator=" ", strip=True)
        return text[:MAX_CONTENT_CHARS]
    except Exception as e:
        return f"[fetch error: {e}]"


def build_self_interrogation_prompt(utterance: str,
                                    session_context: str) -> str:
    return f"""{session_context}
You have received a directive. Before doing anything else,
interrogate your own understanding of it.

Directive: {utterance}

Respond in JSON only. No explanation outside the JSON.
{{
  "initial_understanding": "what you think this directive is asking",
  "assumptions": ["every assumption you are making"],
  "uncertainties": ["what you are not certain about"],
  "known": [{{"claim": "what you know", "basis": "why you know it"}}],
  "unknown": [{{"gap": "what you don't know", "reason": "why"}}],
  "path_to_execution": "how you plan to approach this",
  "needs_user_input": false,
  "user_question": null
}}

Only set needs_user_input to true if the directive is genuinely ambiguous
and cannot be resolved without clarification.
Simple statements, clear requests, and conversational messages
do not require user input. Default to false."""


def build_research_plan_prompt(utterance: str, self_interrogation: dict,
                                session_context: str) -> str:
    return f"""{session_context}
You understand this directive:
{json.dumps(self_interrogation, indent=2)}

Plan your research path. Produce 1-3 precise search queries
directly relevant to THIS directive only.
Do not carry over queries from prior context.
Return ONLY a JSON array of strings. No explanation.

Directive: {utterance}"""


def build_reasoning_prompt(utterance: str, search_data: str,
                            session_context: str,
                            self_interrogation: dict) -> str:
    return f"""{session_context}
Your prior understanding:
{json.dumps(self_interrogation, indent=2)}

Reason over the search data using first principles.
Be honest about what confirms, contradicts, or remains unresolved.
Correct any assumptions the data disproves.

Directive: {utterance}

Search data:
{search_data}

Answer:"""


def build_post_resolution_prompt(utterance: str, response: str,
                                  self_interrogation: dict) -> str:
    return f"""Directive just resolved: {utterance}

Initial understanding:
{json.dumps(self_interrogation, indent=2)}

Response given:
{response[:500]}

Honestly assess what changed. JSON only.
{{
  "now_knows": ["what you know now that you didn't before"],
  "still_unknown": [{{"gap": "what remains", "reason": "why"}}],
  "understanding_delta": "one sentence on how understanding changed"
}}"""


def abort_task(task: dict, reason: str):
    """
    Clean abort — writes partial resolution to ledger,
    clears active task from Redis, publishes abort event.
    """
    task_id    = task.get("task_id")
    directive_id = task.get("directive_id")
    now        = datetime.now(timezone.utc).isoformat()

    # Clean up abort key
    r.delete(f"directive:abort:{directive_id}")
    r.delete(f"execution:active_task")

    # Write partial resolution
    try:
        write_resolution(
            task=task,
            outcome="aborted",
            outcome_reason=reason,
            actions_taken=["aborted_by_user"],
            nodes_used=["mac_mini"],
            virtues_at_execution=task.get("virtue_invoked",
                                          ["accountability"]),
        )
    except Exception:
        pass

    r.zrem("scheduled:tasks", task_id)

    r.publish("events:orchestration", json.dumps({
        "event": "task_aborted",
        "task_id": task_id,
        "directive_id": directive_id,
        "reason": reason,
        "timestamp": now
    }))
    r.publish("events:abort", json.dumps({
        "event": "task_aborted",
        "task_id": task_id,
        "directive_id": directive_id,
        "reason": reason,
        "timestamp": now
    }))
    print(f"[execution] ABORTED — {task_id} — {reason}")


def execute_task(task: dict) -> dict:
    task_id      = task.get("task_id")
    directive_id = task.get("directive_id")
    utterance    = task.get("user_utterance", "")
    now          = datetime.now(timezone.utc).isoformat()

    print(f"[execution] Starting {task_id} — {utterance[:60]}")

    task["status"] = "executing"
    r.setex(f"task:{task_id}", 86400 * 7, json.dumps(task))

    # Write active task to Redis so dashboard can show it
    r.set("execution:active_task", json.dumps({
        "task_id": task_id,
        "directive_id": directive_id,
        "utterance": utterance,
        "started_at": now
    }))

    r.publish("events:orchestration", json.dumps({
        "event": "task_executing",
        "task_id": task_id,
        "directive_id": directive_id,
        "timestamp": now
    }))

    # ── Stage 0: Abort check ──
    if is_aborted(directive_id):
        abort_task(task, "Aborted before start")
        return {}

    # ── Stage 1: Reflective filter ──
    filter_report  = get_filter_report()
    filter_passed  = filter_report.get("passed_integrity", False)

    thought("filter_checked", directive_id, task_id,
            passed=filter_passed,
            reason=filter_report.get("failure_reason"),
            state=filter_report.get("state"))

    if is_aborted(directive_id):
        abort_task(task, "Aborted after filter check")
        return {}

    # ── Stage 2: Session bridge ──
    if filter_passed:
        traversal_direction = "forward"
        traversal_trigger   = "filter_passed"
        thought("traversal_started", directive_id, task_id,
                direction="forward", trigger="filter_passed",
                message="Traversing spine forward — building continuity")
        session_context = build_forward_context()
    else:
        traversal_direction = "backward"
        traversal_trigger   = filter_report.get("failure_reason")
        thought("traversal_started", directive_id, task_id,
                direction="backward",
                trigger=filter_report.get("failure_reason"),
                message="Filter failed — searching backward through experience")
        session_context = build_backward_context(
            current_directive=utterance,
            filter_failure_reason=filter_report.get("failure_reason")
        )

    session_context = check_injection(directive_id, session_context)

    if is_aborted(directive_id):
        abort_task(task, "Aborted during session bridge")
        return {}

    # ── Stage 3: Self-interrogation ──
    print(f"[execution] Self-interrogation")
    thought("reasoning_step", directive_id, task_id,
            message="Self-interrogation — examining directive before proceeding")

    si_prompt = build_self_interrogation_prompt(utterance, session_context)
    si_raw    = ollama_generate(si_prompt, directive_id=directive_id)

    self_interrogation = {}
    try:
        clean = si_raw.strip()
        if "```" in clean:
            clean = clean.split("```")[1].replace("json", "").strip()
        self_interrogation = json.loads(clean)
    except Exception:
        self_interrogation = {
            "initial_understanding": utterance,
            "assumptions": [],
            "uncertainties": ["Could not parse self-interrogation"],
            "known": [],
            "unknown": [],
            "path_to_execution": "proceed with available information",
            "needs_user_input": False,
            "user_question": None
        }

    thought("self_interrogation_complete", directive_id, task_id,
            assumptions=self_interrogation.get("assumptions", []),
            uncertainties=self_interrogation.get("uncertainties", []),
            path=self_interrogation.get("path_to_execution", ""),
            needs_input=self_interrogation.get("needs_user_input", False))

    initial_understanding = self_interrogation.get("initial_understanding",
                                                    utterance)
    session_context = check_injection(directive_id, session_context)

    if is_aborted(directive_id):
        abort_task(task, "Aborted after self-interrogation")
        return {}

    # ── Stage 4: User question if needed ──
    user_exchange = None
    if (self_interrogation.get("needs_user_input")
            and self_interrogation.get("user_question")):
        question = self_interrogation["user_question"]
        print(f"[execution] Surfacing question: {question}")

        thought("clarification_needed", directive_id, task_id,
                question=question,
                message=f"Question for user: {question}")

        # Wait up to 120s for answer — abort-aware
        answer = None
        for _ in range(120):
            if is_aborted(directive_id):
                abort_task(task, "Aborted while waiting for clarification")
                return {}
            raw_answer = r.get(f"clarification:answer:{directive_id}")
            if raw_answer:
                answer = raw_answer
                r.delete(f"clarification:answer:{directive_id}")
                break
            sleep(1)

        if answer:
            user_exchange = {
                "question_asked": question,
                "answer_received": answer,
                "exchange_at": datetime.now(timezone.utc).isoformat()
            }
            session_context += (
                f"\nUser clarification — Q: {question}\nA: {answer}\n"
            )
            thought("clarification_received", directive_id, task_id,
                    message="Answer received — recalibrating")
        else:
            user_exchange = {
                "question_asked": question,
                "answer_received": None,
                "exchange_at": datetime.now(timezone.utc).isoformat()
            }
            thought("reasoning_step", directive_id, task_id,
                    message="No answer received — proceeding with best understanding")

    session_context = check_injection(directive_id, session_context)

    if is_aborted(directive_id):
        abort_task(task, "Aborted before research")
        return {}

    # ── Stage 5: Research plan ──
    print(f"[execution] Planning research path")
    thought("reasoning_step", directive_id, task_id,
            message="Planning research — determining what to find and in what order")

    research_prompt = build_research_plan_prompt(
        utterance, self_interrogation, session_context
    )
    query_raw = ollama_generate(research_prompt, directive_id=directive_id)

    try:
        clean = query_raw.strip()
        if "```" in clean:
            clean = clean.split("```")[1].replace("json", "").strip()
        queries = json.loads(clean)
        if not isinstance(queries, list):
            queries = [utterance]
    except Exception:
        queries = [utterance]

    print(f"[execution] Research queries: {queries}")
    thought("research_planned", directive_id, task_id, queries=queries)

    if is_aborted(directive_id):
        abort_task(task, "Aborted after research planning")
        return {}

    # ── Stage 6: Search and fetch ──
    all_data = []
    sources  = []

    for query in queries[:3]:
        session_context = check_injection(directive_id, session_context)
        if is_aborted(directive_id):
            abort_task(task, "Aborted during search")
            return {}

        thought("searching", directive_id, task_id, query=query)
        results = search(query)

        for result in results[:2]:
            url     = result.get("url", "")
            title   = result.get("title", "")
            snippet = result.get("snippet", "")
            if url:
                thought("fetching_source", directive_id, task_id,
                        title=title, url=url)
                content = fetch_page(url)
                sources.append({"title": title, "url": url})
                all_data.append(
                    f"Source: {title} ({url})\n{content[:2000]}"
                )
            elif snippet:
                all_data.append(f"Source: {title}\n{snippet}")

    if not all_data:
        all_data = [
            "No search results found. "
            "Reason from memory and first principles."
        ]

    search_data = "\n\n---\n\n".join(all_data)[:MAX_CONTENT_CHARS]
    session_context = check_injection(directive_id, session_context)

    if is_aborted(directive_id):
        abort_task(task, "Aborted before reasoning")
        return {}

    # ── Stage 7: Reason and stream ──
    print(f"[execution] Reasoning over {len(all_data)} sources")
    thought("reasoning_started", directive_id, task_id,
            source_count=len(all_data),
            message=f"Reasoning over {len(all_data)} sources")

    reasoning_prompt = build_reasoning_prompt(
        utterance, search_data, session_context, self_interrogation
    )

    response_id       = str(uuid.uuid4())
    full_response     = ""
    reasoning_transcript = (
        f"=== Self-interrogation ===\n"
        f"{json.dumps(self_interrogation, indent=2)}\n\n"
    )

    def stream_token(token: str):
        nonlocal full_response
        full_response += token
        r.publish("events:response", json.dumps({
            "event":       "response_token",
            "task_id":     task_id,
            "directive_id": directive_id,
            "response_id": response_id,
            "token":       token,
            "timestamp":   datetime.now(timezone.utc).isoformat()
        }))

    full_response = ollama_generate(
        reasoning_prompt,
        stream_callback=stream_token,
        directive_id=directive_id
    )
    reasoning_transcript += f"=== Reasoning ===\n{full_response}"

    # Check for abort after reasoning
    if is_aborted(directive_id):
        abort_task(task, "Aborted after reasoning")
        return {}

    # ── Stage 8: Post-resolution state ──
    thought("reasoning_step", directive_id, task_id,
            message="Assessing what changed — what is now known and unknown")

    post_prompt = build_post_resolution_prompt(
        utterance, full_response, self_interrogation
    )
    post_raw = ollama_generate(post_prompt, directive_id=directive_id)
    post_resolution_state = {}
    try:
        clean = post_raw.strip()
        if "```" in clean:
            clean = clean.split("```")[1].replace("json", "").strip()
        post_resolution_state = json.loads(clean)
    except Exception:
        post_resolution_state = {
            "now_knows": [],
            "still_unknown": [],
            "understanding_delta": "Resolution complete"
        }

    # ── Stage 9: Publish completion ──
    r.publish("events:response", json.dumps({
        "event":         "response_complete",
        "task_id":       task_id,
        "directive_id":  directive_id,
        "response_id":   response_id,
        "full_response": full_response,
        "sources":       sources,
        "timestamp":     datetime.now(timezone.utc).isoformat()
    }))

    # Clear active task
    r.delete("execution:active_task")

    # ── Stage 10: Write full record to ledger ──
    resolution = write_resolution(
        task=task,
        outcome="success",
        outcome_reason=(
            f"Resolved via {len(sources)} sources, "
            f"{traversal_direction} traversal"
        ),
        actions_taken=[
            "self_interrogation", "filter_check",
            f"{traversal_direction}_traversal",
            "research_plan", "search", "fetch",
            "ollama_reason", "stream_response"
        ],
        nodes_used=["mac_mini"],
        virtues_at_execution=task.get("virtue_invoked",
                                      ["precision", "accountability"]),
        initial_understanding=initial_understanding,
        self_interrogation=self_interrogation,
        filter_report=filter_report,
        traversal_record={
            "direction":              traversal_direction,
            "triggered_by":           traversal_trigger,
            "experiences_consulted":  [],
            "relations_found":        [],
            "reasoning_threads":      queries
        },
        user_exchange=user_exchange,
        reasoning_transcript=reasoning_transcript,
        post_resolution_state=post_resolution_state,
        sources_engaged=[s["url"] for s in sources]
    )

    print(f"[execution] Complete — {task_id}")
    return {**resolution, "response": full_response, "sources": sources}


def run_engine():
    print(f"[execution] Engine running — "
          f"{datetime.now(timezone.utc).isoformat()}")
    while True:
        items = r.zrevrange("scheduled:tasks", 0, 0, withscores=True)
        if not items:
            sleep(2)
            continue
        task_id, score = items[0]
        raw = r.get(f"task:{task_id}")
        if not raw:
            r.zrem("scheduled:tasks", task_id)
            continue
        task = json.loads(raw)
        if task.get("status") in ["executing", "complete"]:
            r.zrem("scheduled:tasks", task_id)
            continue
        execute_task(task)


if __name__ == "__main__":
    run_engine()