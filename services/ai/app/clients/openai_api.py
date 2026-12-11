"""OpenAI Responses API (GPT-6 Luna) in the turn format the services use (FGL-09-B-R3).

Input: Converse-shaped messages (text, toolUse, toolResult blocks) become Responses input items
(messages, function_call, function_call_output) in the same order; reasoning items the model
returned earlier in this request are passed back as they came (store=False keeps nothing on
the OpenAI side, so their encrypted content travels with the request). Output: reasoning ->
{"openaiItem": item}, text -> {"text"}, function_call -> {"toolUse"}; stopReason and usage as
Converse names them. Only the server's read-only function tools are offered (no built-in
tools). An incomplete answer is an error, never a partial result."""

import json
import threading
import time
from typing import Any

import openai as sdk

from app.core.config import settings
from app.core.errors import ModelError

CONNECT_SECONDS, READ_SECONDS = 3, 30  # same bounds as a Bedrock call
# Reasoning tokens count against max_output_tokens (OpenAI reasoning guide), so a reasoning
# model gets room above the visible JSON size the features ask for.
MIN_OUTPUT_TOKENS = 4096
_lock = threading.Lock()
_client: Any = None


def client() -> Any:
    global _client
    with _lock:
        if _client is None:
            # No SDK retries: a retry would be an extra model call outside the per-request
            # budget and could outlive the deadline. Each call passes its own timeout.
            _client = sdk.OpenAI(
                api_key=settings.openai_api_key.get_secret_value(),
                max_retries=0,
                timeout=sdk.Timeout(READ_SECONDS, connect=CONNECT_SECONDS),
            )
        return _client


def model_for(feature: str) -> str:
    """OPENAI_<FEATURE>_MODEL_ID (chat, taste, quiz) or the shared OPENAI_MODEL_ID."""
    return getattr(settings, f"openai_{feature}_model_id") or settings.openai_model_id


def effort_for(feature: str) -> str:
    return getattr(settings, f"openai_{feature}_reasoning_effort")


def tools(tool_config: dict) -> list[dict]:
    """Converse toolSpecs -> Responses function tools (schemas unchanged; the server still
    validates every input with its own models)."""
    return [
        {
            "type": "function",
            "name": t["toolSpec"]["name"],
            "description": t["toolSpec"]["description"],
            "parameters": t["toolSpec"]["inputSchema"]["json"],
            "strict": False,
        }
        for t in tool_config.get("tools", [])
    ]


def _result_output(result: dict) -> str:
    parts = [json.dumps(c["json"], ensure_ascii=False) if "json" in c else c.get("text", "")
             for c in result.get("content", [])]  # fmt: skip
    return "\n".join(parts)


def _item(block: dict) -> dict | None:
    if "toolUse" in block:
        use = block["toolUse"]
        arguments = json.dumps(use.get("input") or {}, ensure_ascii=False)
        return {"type": "function_call", "call_id": use["toolUseId"], "name": use["name"],
                "arguments": arguments}  # fmt: skip
    if "toolResult" in block:
        result = block["toolResult"]
        return {"type": "function_call_output", "call_id": result["toolUseId"],
                "output": _result_output(result)}  # fmt: skip
    if "openaiItem" in block:
        return block["openaiItem"]  # a reasoning item, passed back as returned
    return None


def input_items(messages: list[dict]) -> list[dict]:
    """Converse turns -> Responses input, block order kept; consecutive text blocks of one turn
    become one message of that role."""
    items: list[dict] = []
    for message in messages:
        texts: list[str] = []
        for block in [*message["content"], {}]:  # {} ends the last run of text
            if "text" in block:
                texts.append(block["text"])
                continue
            if texts:
                items.append({"role": message["role"], "content": "\n".join(texts)})
                texts = []
            if (item := _item(block)) is not None:
                items.append(item)
    return items


def _arguments(raw: str) -> dict:
    try:
        value = json.loads(raw or "{}")
    except ValueError:
        value = None
    # Not an object: an input the tool's own model rejects (unknown field), so it becomes a
    # tool error result instead of a call.
    return value if isinstance(value, dict) else {"_invalid_arguments": True}


def converse_response(response: Any) -> dict:
    if response.status != "completed":
        reason = getattr(response.incomplete_details, "reason", None) or response.status
        raise ModelError(f"OpenAIIncomplete:{reason}")
    blocks: list[dict] = []
    for item in response.output:
        if item.type == "reasoning":
            blocks.append({"openaiItem": item.model_dump(exclude_none=True)})
        elif item.type == "message":
            blocks += [{"text": part.text} for part in item.content if part.type == "output_text"]
        elif item.type == "function_call":
            blocks.append({"toolUse": {"toolUseId": item.call_id, "name": item.name,
                                       "input": _arguments(item.arguments)}})  # fmt: skip
    usage = response.usage
    return {
        "output": {"message": {"role": "assistant", "content": blocks}},
        "stopReason": "tool_use" if any("toolUse" in b for b in blocks) else "end_turn",
        "usage": {
            "inputTokens": usage.input_tokens,
            "outputTokens": usage.output_tokens,  # includes reasoning tokens (billed as output)
            "cacheReadInputTokens": usage.input_tokens_details.cached_tokens or 0,
            "reasoningTokens": usage.output_tokens_details.reasoning_tokens or 0,
        },
    }


def error_code(exc: Exception) -> str:
    """Short internal code; never the message (it can echo request details)."""
    if isinstance(exc, sdk.APITimeoutError):
        return "OpenAITimeout"
    if isinstance(exc, sdk.APIConnectionError):
        return "OpenAIConnection"
    if isinstance(exc, sdk.APIStatusError):
        body = exc.body if isinstance(exc.body, dict) else {}
        detail = body.get("error", body) if isinstance(body.get("error", body), dict) else {}
        if exc.status_code == 429:  # quota/billing vs a short-lived rate limit
            return ("OpenAIQuotaExceeded" if detail.get("code") == "insufficient_quota"
                    else "OpenAIRateLimited")  # fmt: skip
        names = {400: "OpenAIBadRequest", 401: "OpenAIAuthentication",
                 403: "OpenAIPermissionDenied", 404: "OpenAIModelNotFound"}  # fmt: skip
        if exc.status_code in names:
            return names[exc.status_code]
        return "OpenAIServerError" if exc.status_code >= 500 else f"OpenAI{exc.status_code}"
    return type(exc).__name__


def converse(
    messages: list[dict],
    system: list[dict],
    tool_config: dict | None = None,
    *,
    deadline: float | None = None,
    feature: str = "chat",
    temperature: float | None = None,  # noqa: ARG001 - reasoning models refuse it (400)
    max_tokens: int | None = None,
) -> dict:
    timeout = READ_SECONDS
    if deadline is not None:
        timeout = min(READ_SECONDS, max(1.0, deadline - time.monotonic()))
    request: dict[str, Any] = {
        "model": model_for(feature),
        "instructions": "\n\n".join(s["text"] for s in system),
        "input": input_items(messages),
        "reasoning": {"effort": effort_for(feature)},
        "max_output_tokens": max(max_tokens or settings.kino_max_tokens, MIN_OUTPUT_TOKENS),
        "store": False,
        "include": ["reasoning.encrypted_content"],
        "timeout": sdk.Timeout(timeout, connect=CONNECT_SECONDS),
    }
    if tool_config is not None:
        request["tools"] = tools(tool_config)
    try:
        response = client().responses.create(**request)
    except sdk.APIError as exc:
        raise ModelError(error_code(exc)) from None
    return converse_response(response)
