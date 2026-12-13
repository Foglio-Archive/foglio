from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

Text = Annotated[str, Field(min_length=1, max_length=2000, strict=True)]
PositiveId = Annotated[int, Field(gt=0, strict=True)]
Category = Literal["director", "title", "release_year", "actor", "genre"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateSession(Model):
    mode: Literal["all", "genre", "watched"]
    genre_id: PositiveId | None = None

    @model_validator(mode="after")
    def check_mode(self):
        # 장르 조건을 모드와 함께 검증해 잘못된 후보 조회를 막는다.
        if (self.mode == "genre") != (self.genre_id is not None):
            raise ValueError("genre 모드에서만 genre_id를 지정해야 합니다.")
        return self


class Answer(Model):
    question_id: UUID
    selected_option_id: UUID


class User(Model):
    user_id: UUID
    onboarding_completed: StrictBool


class Candidate(Model):
    candidate_id: Text
    text: Text


class Fact(Model):
    fact_id: Text
    movie_id: PositiveId
    movie_title: Text
    # 동명 영화·리메이크를 구분하는 원본 개봉 연도와 개봉 연도 문제용 검증 인물 단서(FGL-10-B-R1).
    release_year: PositiveId
    title_clue: Text | None = None
    credit_clue: Text | None = None
    genre_ids: list[PositiveId]
    category: Category
    correct_candidate_id: Text
    candidates: Annotated[list[Candidate], Field(min_length=4, max_length=4)]
    explanation: Text


class Facts(Model):
    facts: Annotated[list[Fact], Field(min_length=5, max_length=100)]


class GeneratedQuestion(Model):
    fact_id: Text
    movie_id: PositiveId
    category: Category
    text: Text
    options: Annotated[list[Candidate], Field(min_length=4, max_length=4)]
    correct_candidate_id: Text
    explanation: Text


class GeneratedQuiz(Model):
    questions: Annotated[list[GeneratedQuestion], Field(min_length=5, max_length=5)]


class Option(Model):
    id: UUID
    text: str


class PublicQuestion(Model):
    id: UUID
    number: int
    category: Category
    text: str
    options: list[Option]


class QuizSession(Model):
    session_id: UUID
    expires_at: str
    questions: list[PublicQuestion]


class AnswerFeedback(Model):
    question_id: UUID
    selected_option_id: UUID
    correct_option_id: UUID
    is_correct: bool
    explanation: str
    next_question_number: int | None
    completed: bool


class Review(Model):
    question: PublicQuestion
    selected_option_id: UUID
    correct_option_id: UUID
    explanation: str
    related_movie_id: int | None


class QuizResult(Model):
    score: int
    total: Literal[5] = 5
    title: str
    review: list[Review]
