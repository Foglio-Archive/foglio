"""Quiz question generation for Game (FGL-10; Notion 06 §9). Internal, no user data.

One Converse call per request (no tools, temperature 0.2, up to 2048 tokens). The model may
only pick facts and word the questions: every id, option, answer and explanation must equal
the Web fact it names, or the whole result is rejected (502) and Game regenerates (Game owns
the at most 2 retries within 90 s; nothing is retried or patched here)."""

import json
import logging
import re
import time
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.clients import llm
from app.core.config import settings
from app.core.errors import ApiError

log = logging.getLogger("app.quiz")
PROMPT_VERSION = "quiz-v1"
SYSTEM_PROMPT = (Path(__file__).parent.parent / "prompts" / "quiz_system.txt").read_text("utf-8")

Text = Annotated[str, Field(min_length=1, max_length=2000)]
PositiveId = Annotated[int, Field(gt=0, le=2**31 - 1)]
Category = Literal["director", "title", "release_year", "actor", "genre"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Candidate(_Strict):
    candidate_id: Text
    text: Text


class Fact(_Strict):
    """Game's Fact (services/game/app/schemas.py), as Web built and Game forwards it."""

    fact_id: Text
    movie_id: PositiveId
    movie_title: Text
    release_year: PositiveId  # names the film (same-title films, remakes); FGL-10-B-R1
    title_clue: Text | None = None
    credit_clue: Text | None = None  # release_year questions: "<person> 감독 연출|출연"
    genre_ids: list[PositiveId]
    category: Category
    correct_candidate_id: Text
    candidates: Annotated[list[Candidate], Field(min_length=4, max_length=4)]
    explanation: Text

    @model_validator(mode="after")
    def _one_answer(self) -> "Fact":
        ids = [c.candidate_id for c in self.candidates]
        if len(set(ids)) != 4 or self.correct_candidate_id not in ids:
            raise ValueError("후보 ID가 올바르지 않습니다.")
        return self


class GenerateRequest(_Strict):
    facts: Annotated[list[Fact], Field(min_length=5, max_length=100)]
    count: Literal[5]

    @model_validator(mode="after")
    def _unique_facts(self) -> "GenerateRequest":
        if len({f.fact_id for f in self.facts}) != len(self.facts):
            raise ValueError("fact_id가 중복되었습니다.")
        return self


class Question(_Strict):
    fact_id: Text
    movie_id: PositiveId
    category: Category
    text: Annotated[str, Field(min_length=1, max_length=300)]
    options: Annotated[list[Candidate], Field(min_length=4, max_length=4)]
    correct_candidate_id: Text
    explanation: Text


class Quiz(_Strict):
    questions: list[Question]


class ModelOption(BaseModel):
    model_config = ConfigDict(extra="ignore")  # an echoed "text" is ignored, never shown
    candidate_id: Text


class ModelQuestion(BaseModel):
    """What the model writes: which fact, the question wording, the option order and the
    answer id. Option texts, movie, category and explanation come from the verified fact,
    so the model never retypes a name or title (it "corrected" TMDB spellings, FGL-10-B)."""

    model_config = ConfigDict(extra="ignore")
    fact_id: Text
    text: Annotated[str, Field(min_length=1, max_length=300)]
    options: Annotated[list[Text | ModelOption], Field(min_length=4, max_length=4)]
    correct_candidate_id: Text
    movie_id: int | None = None  # when given, must be the fact's
    category: Category | None = None  # when given, must be the fact's


class ModelQuiz(BaseModel):
    model_config = ConfigDict(extra="ignore")
    questions: list[ModelQuestion]


BAD_OUTPUT = (502, "UPSTREAM_ERROR", "유효한 퀴즈를 생성하지 못했습니다.")
UNAVAILABLE = (503, "AI_UNAVAILABLE", "잠시 후 다시 시도해 주세요.")
_JSON = re.compile(r"\{.*\}", re.S)


def norm(value: str) -> str:
    return " ".join(value.split()).casefold()


def option_ids(q: ModelQuestion) -> list[str]:
    return [o if isinstance(o, str) else o.candidate_id for o in q.options]


def check(quiz: ModelQuiz, request: GenerateRequest) -> str | None:
    """Why the model's quiz does not fit the facts, or None when it does."""
    facts = {f.fact_id: f for f in request.facts}
    if len(quiz.questions) != request.count:
        return "count"
    seen_facts, seen_pairs, seen_texts = set(), set(), set()
    for q in quiz.questions:
        fact = facts.get(q.fact_id)
        if fact is None:
            return "unknown_fact"
        if q.fact_id in seen_facts or (fact.movie_id, fact.category) in seen_pairs:
            return "duplicate_fact"
        if (q.movie_id not in (None, fact.movie_id)) or (q.category not in (None, fact.category)):
            return f"fact_mismatch:{fact.category}"
        ids = option_ids(q)
        if len(set(ids)) != 4 or set(ids) != {c.candidate_id for c in fact.candidates}:
            return f"options_mismatch:{fact.category}"
        if q.correct_candidate_id != fact.correct_candidate_id:
            return f"answer_mismatch:{fact.category}"
        text = norm(q.text)
        if text in seen_texts:
            return "duplicate_question"
        if any(norm(c.text) in text for c in fact.candidates):
            return f"answer_in_question:{fact.category}"
        seen_facts.add(q.fact_id)
        seen_pairs.add((fact.movie_id, fact.category))
        seen_texts.add(text)
    return None


def assemble(quiz: ModelQuiz, request: GenerateRequest) -> dict:
    """The response Game expects: verified fact data in the model's chosen order."""
    facts = {f.fact_id: f for f in request.facts}
    questions = []
    for q in quiz.questions:
        fact = facts[q.fact_id]
        texts = {c.candidate_id: c.text for c in fact.candidates}
        questions.append(Question(
            fact_id=fact.fact_id, movie_id=fact.movie_id, category=fact.category,
            text=" ".join(q.text.split()),
            options=[Candidate(candidate_id=i, text=texts[i]) for i in option_ids(q)],
            correct_candidate_id=fact.correct_candidate_id, explanation=fact.explanation,
        ))  # fmt: skip
    return Quiz(questions=questions).model_dump()


def model_input(request: GenerateRequest) -> str:
    facts = [
        f.model_dump(include={"fact_id", "movie_id", "movie_title", "release_year", "title_clue",
                              "credit_clue", "category", "candidates", "correct_candidate_id",
                              "explanation"})
        for f in request.facts
    ]  # fmt: skip
    return json.dumps({"count": request.count, "facts": facts}, ensure_ascii=False)


def generate(request: GenerateRequest, request_id: str, deadline: float) -> dict:
    """Runs in the AI executor. Raises ApiError 502 (bad output) or 503 (Bedrock/deadline)."""
    started, outcome, usage = time.monotonic(), "ok", {}
    try:
        if deadline - time.monotonic() < 3:
            raise ApiError(*UNAVAILABLE)
        try:
            response = llm.converse(
                [{"role": "user", "content": [{"text": model_input(request)}]}],
                [{"text": SYSTEM_PROMPT}],
                feature="quiz",
                deadline=deadline,
                temperature=settings.quiz_temperature,
                max_tokens=settings.quiz_max_tokens,
            )
        except llm.ModelError as exc:
            log.warning("model error request_id=%s code=%s", request_id, exc)
            raise ApiError(*UNAVAILABLE) from None
        usage = response.get("usage") or {}
        blocks = ((response.get("output") or {}).get("message") or {}).get("content") or []
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
        match = _JSON.search(text)
        try:
            quiz = ModelQuiz.model_validate(json.loads(match.group(0))) if match else None
        except (ValueError, ValidationError):
            quiz = None
        reason = "invalid_json" if quiz is None else check(quiz, request)
        if reason:
            outcome = reason
            raise ApiError(*BAD_OUTPUT)
        if time.monotonic() > deadline:
            outcome = "timeout"
            raise ApiError(*UNAVAILABLE)  # finished too late: Game already gave up
        return assemble(quiz, request)
    except ApiError as exc:
        if outcome == "ok":
            outcome = exc.code
        raise
    finally:
        log.info(
            "quiz request_id=%s model=%s prompt=%s outcome=%s facts=%d input_tokens=%d "
            "output_tokens=%d seconds=%.2f",
            request_id, llm.model_label("quiz"), PROMPT_VERSION, outcome, len(request.facts),
            int(usage.get("inputTokens") or 0), int(usage.get("outputTokens") or 0),
            time.monotonic() - started,
        )  # fmt: skip
