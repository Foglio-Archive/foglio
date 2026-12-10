"""POST /api/ai/chat body (Notion 03 §8, docs/contracts/FGL-09-kino.md)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_MESSAGES, MAX_CHARS, MAX_TOTAL = 20, 2000, 12000


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]  # client system/tool/toolResult turns are refused
    content: str = Field(min_length=1, max_length=MAX_CHARS)

    @field_validator("content")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("빈 메시지는 보낼 수 없습니다.")
        return value


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[Message] = Field(min_length=1, max_length=MAX_MESSAGES)
    locale: Literal["ko-KR"]

    @model_validator(mode="after")
    def _shape(self) -> "ChatRequest":
        if sum(len(m.content) for m in self.messages) > MAX_TOTAL:
            raise ValueError(f"메시지 합계는 {MAX_TOTAL}자 이하여야 합니다.")
        if self.messages[-1].role != "user":
            raise ValueError("마지막 메시지는 사용자 메시지여야 합니다.")
        return self
