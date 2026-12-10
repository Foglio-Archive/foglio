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


def converse(
    messages: list[dict],
    system: list[dict],
    tool_config: dict | None = None,
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> dict:
    """One Converse call on the shared client. Each feature passes its own inference
    settings (Kino 0.5/1024, taste 0.3/1024, quiz 0.2/2048); the client is never reconfigured
    per request. Without tool_config no tools are offered (taste, quiz)."""
    request = {
        "modelId": settings.bedrock_model_id,
        "messages": messages,
        "system": system,
        "inferenceConfig": {
            "maxTokens": max_tokens or settings.kino_max_tokens,
            "temperature": settings.kino_temperature if temperature is None else temperature,
        },
    }
    if tool_config is not None:
        request["toolConfig"] = tool_config
    try:
        return client().converse(**request)
    except ClientError as exc:  # e.g. AccessDeniedException, ThrottlingException
        raise BedrockError(str(exc.response.get("Error", {}).get("Code", "ClientError"))) from None
    except BotoCoreError as exc:  # connection, read timeout, credentials
        raise BedrockError(type(exc).__name__) from None
