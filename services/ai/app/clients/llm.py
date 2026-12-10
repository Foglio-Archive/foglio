"""The model provider switch (FGL-09-B-R3): AI_PROVIDER=openai calls GPT-6 Luna over the OpenAI
Responses API, AI_PROVIDER=bedrock (the default) calls Bedrock Converse. Both take and return
the turn format the services already use (Converse-shaped messages, content blocks, stopReason,
usage), so Kino, taste and quiz do not change with the provider. No automatic fallback: a
failed call is a failed call, and rolling back is AI_PROVIDER=bedrock + an AI restart."""

from app.clients import bedrock, openai_api
from app.core.config import settings
from app.core.errors import ModelError

__all__ = ["ModelError", "converse", "model_label"]


def converse(
    messages: list[dict],
    system: list[dict],
    tool_config: dict | None = None,
    *,
    deadline: float | None = None,
    **options,
) -> dict:
    """options: feature ("chat", "taste", "quiz"), temperature, max_tokens. The deadline bounds
    an OpenAI call; a Bedrock call keeps its fixed connect/read limits (clients/bedrock.py)."""
    if settings.ai_provider == "openai":
        return openai_api.converse(messages, system, tool_config, deadline=deadline, **options)
    try:
        return bedrock.converse(messages, system, tool_config, **options)
    except bedrock.BedrockError as exc:
        raise ModelError(str(exc)) from None


def model_label(feature: str) -> str:
    """provider:model[:effort] for metric logs."""
    if settings.ai_provider == "openai":
        return f"openai:{openai_api.model_for(feature)}:{openai_api.effort_for(feature)}"
    return f"bedrock:{bedrock.model_for(feature)}"
