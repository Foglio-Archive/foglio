"""Bedrock Runtime Converse, one shared client (boto3 clients are thread-safe).

Created on first use so health checks and Web features never depend on AWS. Credentials come
from the default chain (local AWS profile/env, EKS Pod Identity); no keys in code or config."""

import threading
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings


class BedrockError(Exception):
    """Any Bedrock failure (auth, model access, throttling, timeout); the detail is logged by
    type only and never shown to the user."""


CONNECT_SECONDS, READ_SECONDS = 3, 30  # a Kino turn measured 0.7-4.6 s (FGL-09-B)
_lock = threading.Lock()
_client: Any = None


def client() -> Any:
    global _client
    with _lock:
        if _client is None:
            _client = boto3.client(
                "bedrock-runtime",
                region_name=settings.bedrock_region,
                # One attempt per call, no SDK retries: a retry could double the time of a
                # call that started near the deadline. A started call cannot be interrupted,
                # so it is bounded here (connect + read); the chat deadline is checked before
                # each call and the SSE stream ends on time regardless (api/chat.py).
                config=Config(
                    connect_timeout=CONNECT_SECONDS,
                    read_timeout=READ_SECONDS,
                    retries={"mode": "standard", "total_max_attempts": 1},
                ),
            )
        return _client


def model_for(feature: str) -> str:
    """BEDROCK_<FEATURE>_MODEL_ID (chat, taste, quiz) or the shared BEDROCK_MODEL_ID. Rolling
    back is an environment change: unset the feature variable or set the Nova id (R3)."""
    return getattr(settings, f"bedrock_{feature}_model_id") or settings.bedrock_model_id


def is_openai(model_id: str) -> bool:
    """OpenAI GPT on Bedrock: global./us. inference profile or the bare id."""
    return model_id.startswith("openai.") or ".openai." in model_id


def is_nova_v1(model_id: str) -> bool:
    """Amazon Nova v1 (Pro, Lite, Micro, Premier), not Nova 2."""
    return "amazon.nova-" in model_id and "amazon.nova-2" not in model_id


NOVA_V1_MIN_TOKENS = 2048


def inference(model_id: str, temperature: float, max_tokens: int) -> dict:
    """Request fields per model family; a setting a model does not take is never sent.

    Nova 2: maxTokens + temperature. Nova v1 (Nova Pro): greedy decoding (temperature 0,
    topK 1) and at least 2048 tokens, as the AWS Nova tool-use troubleshooting guide advises
    against ModelErrorException (R3 live: 11 in 45 Nova Pro turns at temperature 0.5).
    OpenAI GPT (GPT-6 Luna): maxTokens and the reasoning effort in additionalModelRequestFields
    (model card: none/low/medium/high/xhigh/max, default medium); no temperature."""
    if is_nova_v1(model_id):
        return {
            "inferenceConfig": {"maxTokens": max(max_tokens, NOVA_V1_MIN_TOKENS), "temperature": 0},
            "additionalModelRequestFields": {"inferenceConfig": {"topK": 1}},
        }
    if is_openai(model_id):
        return {
            "inferenceConfig": {"maxTokens": max_tokens},
            "additionalModelRequestFields": {
                "reasoning": {"effort": settings.bedrock_reasoning_effort}
            },
        }
    return {"inferenceConfig": {"maxTokens": max_tokens, "temperature": temperature}}


def converse(
    messages: list[dict],
    system: list[dict],
    tool_config: dict | None = None,
    *,
    feature: str = "chat",
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> dict:
    """One Converse call on the shared client. Each feature picks its model (model_for) and passes
    its own settings (Kino 0.5/1024, taste 0.3/1024, quiz 0.2/2048); the client is never
    reconfigured per request. Without tool_config no tools are offered (taste, quiz)."""
    model_id = model_for(feature)
    request = {"modelId": model_id, "messages": messages, "system": system}
    request |= inference(
        model_id,
        settings.kino_temperature if temperature is None else temperature,
        max_tokens or settings.kino_max_tokens,
    )
    if tool_config is not None:
        request["toolConfig"] = tool_config
    try:
        return client().converse(**request)
    except ClientError as exc:  # e.g. AccessDeniedException, ThrottlingException
        raise BedrockError(str(exc.response.get("Error", {}).get("Code", "ClientError"))) from None
    except BotoCoreError as exc:  # connection, read timeout, credentials
        raise BedrockError(type(exc).__name__) from None
