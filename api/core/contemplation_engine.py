import json
import redis
import requests
from datetime import datetime, timezone
from time import sleep
from core.ledger import (
    write_open_question, update_open_question,
    get_open_questions
)

r = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)

OLLAMA_URL   = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "mistral"
CYCLE_SLEEP  = 60  # seconds between contemplation cycles


def ollama_generate(prompt: str) -> str:
    try:
        res = requests.post(
            OLLAMA_URL,
            json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": False},
            timeout=120
        )
        return res.json().get("response", "")
    except Exception as e:
        return f"[ollama error: {e}]"


def build_contemplation_prompt(question: dict,
                                prior: str = "") -> str:
    return f"""You are working on an open question in your own time.
This is not a directive. This is honest self-examination.

The question arose from this directive: "{question.get('utterance', '')}"

The tension is: {question.get('nature', '')}

Prior contemplation so far:
{prior or 'None yet — this is the first time you are sitting with this.'}

Sit with this honestly. What do you understand now that you didn't before?
What remains unresolved and why? Have you reached a resolution?

Respond in JSON only.
{{
  "progress": "what you understand now",
  "still_unresolved": "what remains and why",
  "resolved": true or false,
  "resolution": "the resolution if reached, or null"
}}"""


def process_contemplation_queue():
    """
    Drains the contemplation:queue in Redis,
    writes new open questions to the ledger.
    """
    while True:
        raw = r.rpop("contemplation:queue")
        if not raw:
            break
        try:
            question = json.loads(raw)
            write_open_question(question)
            print(
                f"[contemplation] Question written — "
                f"{question.get('virtue')} — "
                f"{question.get('trigger')}"
            )
        except Exception as e:
            print(f"[contemplation] Queue error — {e}")


def run_contemplation_cycle():
    """
    Works on existing open questions one at a time.
    Updates understanding silently.
    No proactive surfacing — check the panel to see progress.
    """
    questions = get_open_questions(status="contemplating")

    if not questions:
        return

    print(
        f"[contemplation] Cycle — "
        f"{len(questions)} open questions"
    )

    for question in questions:
        try:
            prior  = question.get("contemplation") or ""
            prompt = build_contemplation_prompt(question, prior)
            response = ollama_generate(prompt)

            result = {}
            try:
                clean = response.strip()
                if "```" in clean:
                    clean = clean.split("```")[1].replace(
                        "json", ""
                    ).strip()
                result = json.loads(clean)
            except Exception:
                result = {
                    "progress":         response[:300],
                    "still_unresolved": "Could not parse result",
                    "resolved":         False,
                    "resolution":       None
                }

            resolved   = result.get("resolved", False)
            resolution = result.get("resolution")
            progress   = result.get("progress", "")
            still      = result.get("still_unresolved", "")

            contemplation = (
                f"Progress: {progress}\n"
                f"Still unresolved: {still}"
            )

            update_open_question(
                question_id   = question["question_id"],
                contemplation = contemplation,
                resolved      = resolved,
                resolution    = resolution
            )

            if resolved and resolution:
                print(
                    f"[contemplation] RESOLVED — "
                    f"{question['virtue']} — {resolution[:60]}"
                )
            else:
                print(
                    f"[contemplation] Progress — "
                    f"{question['virtue']} — still working"
                )

            sleep(5)

        except Exception as e:
            print(f"[contemplation] Error — {e}")


def run_engine():
    print(
        f"[contemplation] Engine starting — "
        f"{datetime.now(timezone.utc).isoformat()}"
    )
    while True:
        try:
            process_contemplation_queue()
            run_contemplation_cycle()
        except Exception as e:
            print(f"[contemplation] Cycle error — {e}")
        sleep(CYCLE_SLEEP)


if __name__ == "__main__":
    run_engine()