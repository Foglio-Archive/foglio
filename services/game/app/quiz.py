import asyncio
import math
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import RLock
from uuid import UUID, uuid4

from pydantic import ValidationError

from app.clients import AuthClient, FactsClient, GenerateClient
from app.core.errors import ApiError
from app.schemas import (
    Answer,
    AnswerFeedback,
    CreateSession,
    Fact,
    Facts,
    GeneratedQuiz,
    Option,
    PublicQuestion,
    QuizResult,
    QuizSession,
    Review,
    User,
)

INTERNAL_TIMEOUT = 5
GENERATION_TIMEOUT = 90

TITLES = (
    "이제 시작하는 영화 여행",
    "새내기 관객",
    "시네마 입문자",
    "영화 애호가",
    "시네마 마니아",
    "시네마 마스터",
)
# 제목만으로는 동명 영화·리메이크를 구분할 수 없어 원본 개봉 연도를 함께 쓴다.
# 개봉 연도 문제는 연도 대신 Web이 검증한 인물 단서로 작품을 특정한다.
TEMPLATES = {
    "director": '영화 "{title}"({year})의 감독은 누구일까요?',
    "release_year": '{clue} 영화 "{title}"의 원본 개봉일 기준 개봉 연도는 언제일까요?',
    "actor": '영화 "{title}"({year})에 출연한 배우는 누구일까요?',
    "genre": '영화 "{title}"({year})에 해당하는 장르는 무엇일까요?',
}


@dataclass
class Question:
    public: PublicQuestion
    correct_id: UUID
    explanation: str
    movie_id: int


@dataclass
class Session:
    owner: UUID
    id: UUID
    expires: float
    questions: list[Question]
    answers: dict[UUID, AnswerFeedback] = field(default_factory=dict)


def validate_facts(facts: Facts, selection: CreateSession) -> None:
    # Web의 단일 정답 후보 계약도 확인해 생성 모델의 주장만 신뢰하지 않는다.
    fact_ids = set()
    for fact in facts.facts:
        ids = [c.candidate_id for c in fact.candidates]
        texts = [" ".join(c.text.split()).casefold() for c in fact.candidates]
        if (
            fact.fact_id in fact_ids
            or len(set(ids)) != 4
            or len(set(texts)) != 4
            or any(not text for text in texts)
            or fact.correct_candidate_id not in ids
            or not fact.movie_title.strip()
            or not fact.explanation.strip()
            or (fact.category == "title" and not (fact.title_clue or "").strip())
            or (fact.category == "release_year" and not (fact.credit_clue or "").strip())
            or (selection.mode == "genre" and selection.genre_id not in fact.genre_ids)
        ):
            raise ApiError(502, "UPSTREAM_ERROR", "영화 사실 후보가 올바르지 않습니다.")
        fact_ids.add(fact.fact_id)


def public_text(fact: Fact) -> str:
    # 자유 생성 질문 대신 사실 분류에 맞는 의미가 고정된 문장을 사용한다.
    if fact.category == "title":
        # Web이 검증한 고유 특징을 사용해 여러 영화 제목 중 단일 정답을 식별한다.
        return f'"{fact.title_clue}"에 해당하는 영화의 제목은 무엇일까요?'
    return TEMPLATES[fact.category].format(
        title=fact.movie_title, year=fact.release_year, clue=fact.credit_clue
    )


def validate_quiz(facts: Facts, generated: GeneratedQuiz) -> list[Question]:
    # 근거와 선지를 모두 비교한 뒤 공개 ID를 만들어 내부 식별자 노출을 막는다.
    by_id = {fact.fact_id: fact for fact in facts.facts}
    seen_facts, seen_texts, seen_public = set(), set(), set()
    questions = []
    for item in generated.questions:
        fact = by_id.get(item.fact_id)
        normalized = " ".join(item.text.split()).casefold()
        if fact is None or item.fact_id in seen_facts or normalized in seen_texts or not normalized:
            raise ValueError("중복되거나 근거가 없는 문제")
        candidates = {c.candidate_id: c.text for c in fact.candidates}
        options = {c.candidate_id: c.text for c in item.options}
        if (
            item.movie_id != fact.movie_id
            or item.category != fact.category
            or len(options) != 4
            or options != candidates
            or item.correct_candidate_id != fact.correct_candidate_id
            or item.explanation != fact.explanation
        ):
            raise ValueError("사실과 다른 생성 결과")
        text = public_text(fact)
        if text in seen_public or any(
            c.text.casefold() in text.casefold() for c in fact.candidates
        ):
            raise ValueError("중복된 공개 질문")
        shuffled = list(fact.candidates)
        secrets.SystemRandom().shuffle(shuffled)
        public_options = [Option(id=uuid4(), text=c.text) for c in shuffled]
        correct = next(
            option.id
            for candidate, option in zip(shuffled, public_options, strict=True)
            if candidate.candidate_id == fact.correct_candidate_id
        )
        questions.append(
            Question(
                PublicQuestion(
                    id=uuid4(),
                    number=len(questions) + 1,
                    category=fact.category,
                    text=text,
                    options=public_options,
                ),
                correct,
                fact.explanation,
                fact.movie_id,
            )
        )
        seen_facts.add(item.fact_id)
        seen_texts.add(normalized)
        seen_public.add(text)
    return questions


class QuizService:
    def __init__(
        self,
        auth: AuthClient,
        facts: FactsClient,
        generate: GenerateClient,
        clock: Callable[[], float] = time.time,
    ):
        # 테스트 시각 주입과 잠금으로 만료 및 순차 제출 판정을 일정하게 유지한다.
        self.auth, self.facts, self.generate, self.clock = auth, facts, generate, clock
        self.sessions: dict[UUID, Session] = {}
        self.by_user: dict[UUID, UUID] = {}
        self.creations: dict[UUID, list[float]] = {}
        self.lock = RLock()

    async def authenticate(self, cookie: str | None) -> User:
        # 세션 소유권을 보기 전 매 요청마다 Web 인증과 온보딩을 확인한다.
        if not cookie:
            raise ApiError(401, "AUTH_REQUIRED", "로그인이 필요합니다.")
        try:
            async with asyncio.timeout(INTERNAL_TIMEOUT):
                user = await self.auth.validate(cookie)
        except TimeoutError as exc:
            raise ApiError(503, "UPSTREAM_UNAVAILABLE", "인증 서비스를 확인해 주세요.") from exc
        if not user.onboarding_completed:
            raise ApiError(409, "ONBOARDING_REQUIRED", "온보딩을 완료해 주세요.")
        return user

    async def create(
        self, user: User, selection: CreateSession, cookie: str | None = None
    ) -> QuizSession:
        # 실패한 요청도 생성 제한에 포함해 반복 생성으로 인한 과금을 제한한다.
        with self.lock:
            now = self.clock()
            self.creations = {
                uid: [t for t in times if t > now - 60]
                for uid, times in self.creations.items()
                if times[-1] > now - 60
            }
            times = self.creations.setdefault(user.user_id, [])
            if len(times) >= 3:
                raise ApiError(
                    429,
                    "RATE_LIMITED",
                    "잠시 후 새 게임을 시작해 주세요.",
                    math.ceil(times[0] + 60 - now),
                )
            times.append(now)
        try:
            async with asyncio.timeout(INTERNAL_TIMEOUT):
                facts = await self.facts.fetch(selection, cookie)
        except TimeoutError as exc:
            raise ApiError(503, "UPSTREAM_UNAVAILABLE", "영화 정보를 불러올 수 없습니다.") from exc
        validate_facts(facts, selection)
        try:
            # 세 번의 생성 전체가 90초를 넘지 않게 취소 가능한 상한을 둔다.
            async with asyncio.timeout(GENERATION_TIMEOUT):
                for attempt in range(3):
                    try:
                        generated = await self.generate.generate(facts)
                        questions = validate_quiz(facts, generated)
                        break
                    except (ValidationError, ValueError) as exc:
                        if attempt == 2:
                            raise ApiError(
                                502, "UPSTREAM_ERROR", "유효한 퀴즈를 생성하지 못했습니다."
                            ) from exc
        except TimeoutError as exc:
            raise ApiError(503, "AI_UNAVAILABLE", "퀴즈 생성 시간이 초과되었습니다.") from exc
        with self.lock:
            # 새 퀴즈가 준비된 뒤에만 이전 게임을 폐기한다.
            previous = self.by_user.get(user.user_id)
            if previous:
                self.sessions.pop(previous, None)
            session = Session(user.user_id, uuid4(), self.clock() + 1800, questions)
            self.sessions[session.id] = session
            self.by_user[user.user_id] = session.id
            return QuizSession(
                session_id=session.id,
                expires_at=datetime.fromtimestamp(session.expires, UTC)
                .isoformat()
                .replace("+00:00", "Z"),
                questions=[q.public for q in questions],
            )

    def owned(self, user: User, session_id: UUID) -> Session:
        # 소유권을 먼저 검사해 다른 사용자의 만료 여부도 노출하지 않는다.
        session = self.sessions.get(session_id)
        if session is None or session.owner != user.user_id:
            raise ApiError(404, "NOT_FOUND", "퀴즈 세션을 찾을 수 없습니다.")
        if self.clock() >= session.expires:
            session.questions.clear()
            session.answers.clear()
            raise ApiError(410, "QUIZ_EXPIRED", "퀴즈가 만료되었습니다. 새 게임을 시작해 주세요.")
        return session

    def answer(self, user: User, session_id: UUID, answer: Answer) -> AnswerFeedback:
        # 멱등 확인부터 저장까지 잠가 동시 답안이 두 번 반영되는 일을 막는다.
        with self.lock:
            session = self.owned(user, session_id)
            previous = session.answers.get(answer.question_id)
            if previous:
                if previous.selected_option_id != answer.selected_option_id:
                    raise ApiError(409, "ALREADY_ANSWERED", "이미 답한 문제입니다.")
                return previous
            index = len(session.answers)
            if index >= 5 or session.questions[index].public.id != answer.question_id:
                raise ApiError(409, "QUIZ_OUT_OF_ORDER", "문제를 순서대로 풀어 주세요.")
            question = session.questions[index]
            if answer.selected_option_id not in {o.id for o in question.public.options}:
                raise ApiError(422, "VALIDATION_ERROR", "해당 문제의 보기를 선택해 주세요.")
            feedback = AnswerFeedback(
                question_id=answer.question_id,
                selected_option_id=answer.selected_option_id,
                correct_option_id=question.correct_id,
                is_correct=answer.selected_option_id == question.correct_id,
                explanation=question.explanation,
                next_question_number=index + 2 if index < 4 else None,
                completed=index == 4,
            )
            session.answers[answer.question_id] = feedback
            return feedback

    def result(self, user: User, session_id: UUID) -> QuizResult:
        # 다섯 답이 모두 확정된 뒤에만 전체 정답과 해설을 공개한다.
        with self.lock:
            session = self.owned(user, session_id)
            if len(session.answers) != 5:
                raise ApiError(409, "QUIZ_NOT_COMPLETE", "모든 문제에 답해 주세요.")
            score = sum(answer.is_correct for answer in session.answers.values())
            return QuizResult(
                score=score,
                title=TITLES[score],
                review=[
                    Review(
                        question=q.public,
                        selected_option_id=session.answers[q.public.id].selected_option_id,
                        correct_option_id=q.correct_id,
                        explanation=q.explanation,
                        related_movie_id=q.movie_id,
                    )
                    for q in session.questions
                ],
            )

    def delete(self, user: User, session_id: UUID) -> None:
        # 삭제 재시도는 성공으로 처리하되 타인 세션과 만료 상태는 보호한다.
        with self.lock:
            if session_id not in self.sessions:
                return
            self.owned(user, session_id)
            self.sessions.pop(session_id)
            self.by_user.pop(user.user_id, None)
