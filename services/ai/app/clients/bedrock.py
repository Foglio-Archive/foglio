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


_lock = threading.Lock()
_client: Any = None


def client() -> Any:
    global _client
    with _lock:
        if _client is None:
            _client = boto3.client(
                "bedrock-runtime",
                region_name=settings.bedrock_region,
                config=Config(
                    connect_timeout=5,
                    read_timeout=60,  # the 90 s chat deadline is checked before every call
                    retries={"mode": "standard", "max_attempts": 2},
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
