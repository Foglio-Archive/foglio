"""Search typo suggestion (FGL-16-B, docs/contracts/FGL-16-B-search-person.md §5).

One short model call without tools. The query is untrusted: it reaches the model only as a
JSON string inside <query> delimiters (with < and > escaped, so it cannot close them), and
only a validated, short, different suggestion comes back. Every failure is "no suggestion"."""

import json
import logging
import re
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app.clients import llm

log = logging.getLogger("app.suggest")
PROMPT_VERSION = "suggest-v1"
SYSTEM_PROMPT = (Path(__file__).parent.parent / "prompts" / "suggest_system.txt").read_text("utf-8")
MAX_LENGTH = 100
MAX_TOKENS = 128
NONE = {"suggestion": None, "kind": None}
_JSON = re.compile(r"\{.*\}", re.S)


class Answer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    suggestion: str | None = None
    kind: Literal["movie", "person"] | None = None


def model_input(q: str) -> str:
    """The query as data: a JSON string whose < and > are \\u escapes (decodes to q exactly)."""
    quoted = json.dumps(q, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
    return f"<query>{quoted}</query>"


def _same(a: str, b: str) -> bool:
    """Equal after trimming, collapsing whitespace runs and ignoring case: a spacing fix
    (톰크루즈 -> 톰 크루즈) is a suggestion, a case-only change is not."""
    return " ".join(a.split()).casefold() == " ".join(b.split()).casefold()


def parse(text: str, q: str) -> dict:
    match = _JSON.search(text)
    try:
        answer = Answer.model_validate(json.loads(match.group(0))) if match else None
    except (ValueError, ValidationError):
        return NONE
    if answer is None or answer.suggestion is None or answer.kind is None:
        return NONE
    suggestion = answer.suggestion.strip()
    if (
        not suggestion
        or len(suggestion) > MAX_LENGTH
        or not suggestion.isprintable()
        or _same(suggestion, q)
    ):
        return NONE
    return {"suggestion": suggestion, "kind": answer.kind}


def suggest(q: str, request_id: str, deadline: float) -> dict:
    """Runs in the AI executor (blocking model call). Never raises for a model problem."""
    started, outcome = time.monotonic(), "ok"
    try:
        response = llm.converse(
            [{"role": "user", "content": [{"text": model_input(q)}]}],
            [{"text": SYSTEM_PROMPT}],
            feature="suggest",
            deadline=deadline,
            temperature=0,
            max_tokens=MAX_TOKENS,
        )
        blocks = ((response.get("output") or {}).get("message") or {}).get("content") or []
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
        result = parse(text, q)
        outcome = "suggested" if result["suggestion"] else "none"
        return result
    except llm.ModelError as exc:
        outcome = f"model_error:{exc}"
        return NONE
    finally:  # metrics only: never the query or the suggestion
        log.info(
            "suggest request_id=%s model=%s prompt=%s outcome=%s seconds=%.2f",
            request_id, llm.model_label("suggest"), PROMPT_VERSION, outcome,
            time.monotonic() - started,
        )  # fmt: skip
