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


def converse(messages: list[dict], system: list[dict], tool_config: dict) -> dict:
    try:
        return client().converse(
            modelId=settings.bedrock_model_id,
            messages=messages,
            system=system,
            toolConfig=tool_config,
            inferenceConfig={
                "maxTokens": settings.kino_max_tokens,
                "temperature": settings.kino_temperature,
            },
        )
    except ClientError as exc:  # e.g. AccessDeniedException, ThrottlingException
        raise BedrockError(str(exc.response.get("Error", {}).get("Code", "ClientError"))) from None
    except BotoCoreError as exc:  # connection, read timeout, credentials
        raise BedrockError(type(exc).__name__) from None
