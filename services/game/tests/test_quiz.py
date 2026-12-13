import asyncio
from copy import deepcopy
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app import quiz
from app.core.errors import ApiError
from app.main import app
from app.quiz import QuizService
from app.schemas import Facts, GeneratedQuiz, User

BASE = "/api/game/quiz/sessions"
ORIGIN = "http://localhost:3000"


class Clock:
    def __init__(self):
        # 실제 대기 없이 경계 시각을 재현한다.
        self.now = 1_800_000_000.0

    def __call__(self):
        # 서비스와 테스트가 같은 가상 시각을 사용한다.
        return self.now


class FakeAuth:
    def __init__(self):
        # 서로 다른 쿠키에 서로 다른 사용자 소유권을 부여한다.
        self.users = {
            key: User(user_id=uuid4(), onboarding_completed=True) for key in ("first", "second")
        }
        self.calls = []
        self.failure = None

    async def validate(self, cookie):
        # 인증 장애와 로그인 만료를 네트워크 없이 재현한다.
        self.calls.append(cookie)
        if self.failure:
            raise self.failure
        if cookie not in self.users:
            raise ApiError(401, "AUTH_REQUIRED", "로그인이 필요합니다.")
        return self.users[cookie]


class FakeFacts:
    def __init__(self):
        # 다섯 분류의 검증 후보와 단일 정답을 고정한다.
        groups = [
            ("director", ["감독 가", "감독 나", "감독 다", "감독 라"]),
            ("title", ["작품 가", "작품 나", "작품 다", "작품 라"]),
            ("release_year", ["2010", "2011", "2012", "2013"]),
            ("actor", ["배우 가", "배우 나", "배우 다", "배우 라"]),
            ("genre", ["SF", "코미디", "공포", "다큐멘터리"]),
        ]
        self.data = Facts(
            facts=[
                {
                    "fact_id": f"fact-{i}",
                    "movie_id": 1000 + i,
                    "movie_title": f"검증 영화 {i}",
                    "release_year": 2014,
                    "title_clue": "우주 탐사 중 웜홀을 통과하는 작품"
                    if category == "title"
                    else None,
                    "credit_clue": "검증 감독 연출" if category == "release_year" else None,
                    "genre_ids": [28, 878],
                    "category": category,
                    "correct_candidate_id": f"correct-{i}",
                    "candidates": [
                        {
                            "candidate_id": f"correct-{i}" if j == 0 else f"wrong-{i}-{j}",
                            "text": text,
                        }
                        for j, text in enumerate(texts)
                    ],
                    "explanation": f"검증 영화 {i}의 정답은 {texts[0]}입니다.",
                }
                for i, (category, texts) in enumerate(groups)
            ]
        )
        self.calls = []

    async def fetch(self, selection, cookie=None):
        # 선택 조건 전달 여부를 기록한다.
        self.calls.append(selection)
        return self.data


class FakeGenerate:
    def __init__(self):
        # 재생성 횟수와 다양한 계약 위반을 제어한다.
        self.calls = 0
        self.invalid = 0
        self.mutate = None
        self.failure = None

    async def generate(self, facts):
        # 사실 DTO 외 사용자 정보가 없는 인터페이스로 문제를 생성한다.
        self.calls += 1
        if self.failure:
            raise self.failure
        data = {
            "questions": [
                {
                    "fact_id": f.fact_id,
                    "movie_id": f.movie_id,
                    "category": f.category,
                    "text": f"원본 질문 {i}",
                    "options": [c.model_dump() for c in f.candidates],
                    "correct_candidate_id": f.correct_candidate_id,
                    "explanation": f.explanation,
                }
                for i, f in enumerate(facts.facts)
            ]
        }
        if self.calls <= self.invalid:
            data["questions"][0]["correct_candidate_id"] = "wrong-0-1"
        if self.mutate:
            self.mutate(data)
        return GeneratedQuiz.model_validate(data)


@pytest.fixture
def setup():
    # 전역 앱 저장소를 복원해 기존 헬스 테스트와 간섭하지 않는다.
    auth, facts, generate, clock = FakeAuth(), FakeFacts(), FakeGenerate(), Clock()
    game = QuizService(auth, facts, generate, clock)
    old = app.state.quiz
    app.state.quiz = game
    with TestClient(app) as client:
        client.cookies.set("foglio_session", "first")
        client.headers["Origin"] = ORIGIN
        yield client, game, auth, facts, generate, clock
    app.state.quiz = old


def create(client, **body):
    # 테스트 실패 시 생성 오류 본문까지 확인한다.
    result = client.post(BASE, json=body or {"mode": "all"})
    assert result.status_code == 201, result.text
    return result.json()


def submit(client, session, index=0, option=0):
    # 공개 ID로만 답안을 제출한다.
    question = session["questions"][index]
    return client.post(
        f"{BASE}/{session['session_id']}/answers",
        json={
            "question_id": question["id"],
            "selected_option_id": question["options"][option]["id"],
        },
    )


def code(response, status, expected):
    # 오류 형식과 추적 헤더도 모든 실패 경로에서 함께 검증한다.
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert set(error) == {"code", "message", "fields", "request_id"}
    assert error["code"] == expected
    assert error["request_id"] == response.headers["X-Request-ID"]
    assert response.headers["Cache-Control"] == "no-store"


def test_create_no_answers_or_internal_ids(setup):
    # 허용 필드 전체를 검사해 정답이나 근거가 중첩돼 노출되는 회귀를 막는다.
    client, _, _, facts, _, clock = setup
    session = create(client)
    assert set(session) == {"session_id", "expires_at", "questions"}
    assert len(session["questions"]) == 5
    assert session["expires_at"] == "2027-01-15T08:30:00Z"
    ids = set()
    for number, question in enumerate(session["questions"], 1):
        assert set(question) == {"id", "number", "category", "text", "options"}
        assert question["number"] == number
        assert len(question["options"]) == 4
        ids.add(UUID(question["id"]))
        for option in question["options"]:
            assert set(option) == {"id", "text"}
            ids.add(UUID(option["id"]))
    assert len(ids) == 25
    for fact in facts.data.facts:
        assert fact.fact_id not in str(session)
        assert fact.explanation not in str(session)
        assert fact.correct_candidate_id not in str(session)


def test_genre_filter_forwarded(setup):
    # 장르 후보 조회에 선택한 ID가 유지된다.
    client, _, _, facts, _, _ = setup
    create(client, mode="genre", genre_id=28)
    assert facts.calls[0].genre_id == 28


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"mode": "other"},
        {"mode": "genre"},
        {"mode": "all", "genre_id": 28},
        {"mode": "genre", "genre_id": 0},
        {"mode": "genre", "genre_id": True},
        {"mode": "all", "user_id": "forged"},
    ],
)
def test_invalid_creation(setup, body):
    # 모드 조합과 임의 사용자 주입을 거부한다.
    code(setup[0].post(BASE, json=body), 422, "VALIDATION_ERROR")


def test_order_and_idempotency(setup):
    # 순서 위반은 채점하지 않고 같은 제출의 피드백은 진행 후에도 보존한다.
    client = setup[0]
    session = create(client)
    code(submit(client, session, 1), 409, "QUIZ_OUT_OF_ORDER")
    first = submit(client, session)
    assert first.status_code == 200
    assert first.json()["next_question_number"] == 2
    assert first.json()["completed"] is False
    assert submit(client, session).json() == first.json()
    code(submit(client, session, option=1), 409, "ALREADY_ANSWERED")
    submit(client, session, 1)
    assert submit(client, session).json() == first.json()


def test_unknown_option_and_question(setup):
    # 다른 문제의 보기나 임의 문제 ID는 진행 상태를 바꾸지 않는다.
    client = setup[0]
    session = create(client)
    path = f"{BASE}/{session['session_id']}/answers"
    body = {
        "question_id": session["questions"][0]["id"],
        "selected_option_id": session["questions"][1]["options"][0]["id"],
    }
    code(client.post(path, json=body), 422, "VALIDATION_ERROR")
    body["question_id"] = str(uuid4())
    code(client.post(path, json=body), 409, "QUIZ_OUT_OF_ORDER")
    assert submit(client, session).status_code == 200


def test_result_requires_completion(setup):
    # 빈 게임과 일부 제출 게임 모두 전체 정답 공개를 막는다.
    client = setup[0]
    session = create(client)
    path = f"{BASE}/{session['session_id']}/result"
    code(client.get(path), 409, "QUIZ_NOT_COMPLETE")
    submit(client, session)
    code(client.get(path), 409, "QUIZ_NOT_COMPLETE")


@pytest.mark.parametrize(
    "score,title",
    [
        (0, "이제 시작하는 영화 여행"),
        (1, "새내기 관객"),
        (2, "시네마 입문자"),
        (3, "영화 애호가"),
        (4, "시네마 마니아"),
        (5, "시네마 마스터"),
    ],
)
def test_completed_score_titles_and_reviews(setup, score, title):
    # 섞인 보기에서도 모든 점수와 칭호 및 다섯 해설을 검증한다.
    client, _, _, facts, _, _ = setup
    session = create(client)
    first = None
    for i, question in enumerate(session["questions"]):
        correct = facts.data.facts[i].candidates[0].text
        index = next(
            j for j, o in enumerate(question["options"]) if (o["text"] == correct) == (i < score)
        )
        result = submit(client, session, i, index)
        assert result.status_code == 200
        if i == 0:
            first = (index, result.json())
    assert result.json()["completed"] is True
    assert result.json()["next_question_number"] is None
    result = client.get(f"{BASE}/{session['session_id']}/result")
    assert result.status_code == 200
    assert result.json()["score"] == score
    assert result.json()["title"] == title
    assert result.json()["total"] == 5
    assert len(result.json()["review"]) == 5
    for i, review in enumerate(result.json()["review"]):
        assert review["question"] == session["questions"][i]
        assert review["explanation"] == facts.data.facts[i].explanation
        assert review["related_movie_id"] == facts.data.facts[i].movie_id
    assert submit(client, session, option=first[0]).json() == first[1]


@pytest.mark.parametrize("operation", ["answer", "result", "delete"])
def test_expiry_exact_boundary(setup, operation):
    # TTL은 마지막 답안 제출로 연장되지 않고 정확히 30분에 만료된다.
    client, _, _, _, _, clock = setup
    session = create(client)
    clock.now += 1799
    assert submit(client, session).status_code == 200
    clock.now += 1
    path = f"{BASE}/{session['session_id']}"
    result = {
        "answer": lambda: submit(client, session),
        "result": lambda: client.get(path + "/result"),
        "delete": lambda: client.delete(path),
    }[operation]()
    code(result, 410, "QUIZ_EXPIRED")


@pytest.mark.parametrize("expired", [False, True])
def test_other_user_blocked_all_endpoints(setup, expired):
    # 타인은 정답뿐 아니라 만료 상태와 삭제 권한도 얻지 못한다.
    client, _, _, _, _, clock = setup
    session = create(client)
    if expired:
        clock.now += 1800
    client.cookies.set("foglio_session", "second")
    code(submit(client, session), 404, "NOT_FOUND")
    code(client.get(f"{BASE}/{session['session_id']}/result"), 404, "NOT_FOUND")
    code(client.delete(f"{BASE}/{session['session_id']}"), 404, "NOT_FOUND")


def test_rate_limit_and_boundary_per_user(setup):
    # 이동 구간 내 네 번째 요청만 막고 다른 사용자는 별도 집계한다.
    client, _, _, _, generate, clock = setup
    for _ in range(3):
        create(client)
    result = client.post(BASE, json={"mode": "all"})
    code(result, 429, "RATE_LIMITED")
    assert result.headers["Retry-After"] == "60"
    assert generate.calls == 3
    client.cookies.set("foglio_session", "second")
    create(client)
    client.cookies.set("foglio_session", "first")
    clock.now += 60
    create(client)


def test_new_session_discards_previous_and_delete_idempotent(setup):
    # 사용자당 활성 세션은 하나이고 삭제는 본문 없이 반복 가능하다.
    client, game, _, _, _, _ = setup
    previous = create(client)
    current = create(client)
    assert len(game.sessions) == 1
    code(submit(client, previous), 404, "NOT_FOUND")
    path = f"{BASE}/{current['session_id']}"
    for _ in range(2):
        result = client.delete(path)
        assert result.status_code == 204
        assert result.content == b""
    code(submit(client, current), 404, "NOT_FOUND")


@pytest.mark.parametrize("operation", ["create", "answer", "result", "delete"])
def test_auth_down_never_bypassed(setup, operation):
    # 기존 세션의 모든 경로도 인증 서비스 장애 때 닫힌다.
    client, _, auth, _, _, _ = setup
    session = create(client)
    auth.failure = ApiError(503, "UPSTREAM_UNAVAILABLE", "인증 서비스 장애")
    path = f"{BASE}/{session['session_id']}"
    result = {
        "create": lambda: client.post(BASE, json={"mode": "all"}),
        "answer": lambda: submit(client, session),
        "result": lambda: client.get(path + "/result"),
        "delete": lambda: client.delete(path),
    }[operation]()
    code(result, 503, "UPSTREAM_UNAVAILABLE")


def test_auth_and_onboarding_required(setup):
    # 쿠키 부재, 만료, 온보딩 미완료를 구별한다.
    client, _, auth, _, generate, _ = setup
    client.cookies.clear()
    code(client.post(BASE, json={"mode": "all"}), 401, "AUTH_REQUIRED")
    assert not auth.calls
    client.cookies.set("foglio_session", "expired")
    code(client.post(BASE, json={"mode": "all"}), 401, "AUTH_REQUIRED")
    client.cookies.set("foglio_session", "first")
    auth.users["first"].onboarding_completed = False
    code(client.post(BASE, json={"mode": "all"}), 409, "ONBOARDING_REQUIRED")
    assert generate.calls == 0


@pytest.mark.parametrize("invalid,expected", [(1, 2), (2, 3), (3, 3)])
def test_generation_retry_limit(setup, invalid, expected):
    # 최대 두 번 재생성하고 계속 잘못된 정답이면 세션을 만들지 않는다.
    client, game, _, _, generate, _ = setup
    generate.invalid = invalid
    response = client.post(BASE, json={"mode": "all"})
    if invalid < 3:
        assert response.status_code == 201
    else:
        code(response, 502, "UPSTREAM_ERROR")
        assert not game.sessions
    assert generate.calls == expected


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d["questions"].pop(),
        lambda d: d["questions"][0]["options"].pop(),
        lambda d: d["questions"][0].update(movie_id=999),
        lambda d: d["questions"][0].update(category="actor"),
        lambda d: d["questions"][0].update(fact_id="unknown"),
        lambda d: d["questions"][0].update(explanation="조작한 해설"),
        lambda d: d["questions"][0]["options"][0].update(text="조작한 보기"),
        lambda d: d["questions"][0]["options"].__setitem__(
            1, deepcopy(d["questions"][0]["options"][0])
        ),
        lambda d: d["questions"].__setitem__(1, deepcopy(d["questions"][0])),
        lambda d: d["questions"][1].update(text=d["questions"][0]["text"]),
    ],
)
def test_invalid_generation_never_accepted(setup, mutation):
    # 개수, 근거, 중복, 변조를 모두 재생성 대상에 포함한다.
    client, game, _, _, generate, _ = setup
    generate.mutate = mutation
    code(client.post(BASE, json={"mode": "all"}), 502, "UPSTREAM_ERROR")
    assert generate.calls == 3
    assert not game.sessions


def test_generation_failure_preserves_previous_and_counts_rate(setup):
    # 실패한 새 게임이 기존 퀴즈를 지우거나 생성 제한을 우회하지 못한다.
    client, _, _, _, generate, _ = setup
    session = create(client)
    generate.failure = ApiError(503, "AI_UNAVAILABLE", "생성 장애")
    for _ in range(2):
        code(client.post(BASE, json={"mode": "all"}), 503, "AI_UNAVAILABLE")
    code(client.post(BASE, json={"mode": "all"}), 429, "RATE_LIMITED")
    for i in range(5):
        assert submit(client, session, i).status_code == 200
    assert client.get(f"{BASE}/{session['session_id']}/result").status_code == 200


@pytest.mark.parametrize("bad_fact", ["genre", "duplicate", "ambiguous", "title_clue", "leak"])
def test_invalid_fact_candidates(setup, bad_fact):
    # Web 근거가 계약을 어기면 생성 전에 거부하거나 공개 질문 검증에서 차단한다.
    client, _, _, facts, generate, _ = setup
    if bad_fact == "genre":
        facts.data.facts[0].genre_ids = [878]
    elif bad_fact == "duplicate":
        facts.data.facts[1].fact_id = facts.data.facts[0].fact_id
    elif bad_fact == "ambiguous":
        facts.data.facts[0].candidates[1].text = facts.data.facts[0].candidates[0].text
    elif bad_fact == "title_clue":
        facts.data.facts[1].title_clue = None
    else:
        facts.data.facts[1].title_clue = facts.data.facts[1].candidates[0].text
    code(client.post(BASE, json={"mode": "genre", "genre_id": 28}), 502, "UPSTREAM_ERROR")
    assert generate.calls == (3 if bad_fact == "leak" else 0)


def test_auth_called_for_every_operation_and_request_id(setup):
    # 이미 만들어진 세션에서도 매 요청의 원본 쿠키를 다시 검증한다.
    client, _, auth, _, _, _ = setup
    session = create(client)
    submit(client, session)
    client.get(f"{BASE}/{session['session_id']}/result")
    response = client.delete(
        f"{BASE}/{session['session_id']}", headers={"X-Request-ID": "req-test"}
    )
    assert response.headers["X-Request-ID"] == "req-test"
    assert auth.calls == ["first"] * 4


def test_auth_coroutine_timeout(setup, monkeypatch):
    # 타임아웃 변환은 내부 HTTP 구현과 독립적으로 보장한다.
    client, _, auth, _, _, _ = setup

    async def timeout(cookie):
        # 느린 인증 대신 즉시 시간 초과를 재현한다.
        raise TimeoutError

    monkeypatch.setattr(auth, "validate", timeout)
    code(client.post(BASE, json={"mode": "all"}), 503, "UPSTREAM_UNAVAILABLE")


def test_generation_timeout(setup, monkeypatch):
    # 생성 제한 시간 오류를 사용자용 장애 응답으로 변환한다.
    client, _, _, _, generate, _ = setup

    async def timeout(facts):
        # 네트워크 없이 취소와 같은 시간 초과를 재현한다.
        await asyncio.sleep(0)
        raise TimeoutError

    monkeypatch.setattr(generate, "generate", timeout)
    code(client.post(BASE, json={"mode": "all"}), 503, "AI_UNAVAILABLE")


@pytest.mark.parametrize("stage", ["auth", "facts", "generate"])
def test_deadline_cancels_slow_client(setup, monkeypatch, stage):
    # 실제 대기 중인 클라이언트가 기한에 취소되고 인증 우회나 세션 저장이 없는지 확인한다.
    client, game, auth, facts, generate, _ = setup
    monkeypatch.setattr(quiz, "INTERNAL_TIMEOUT", 0.01)
    monkeypatch.setattr(quiz, "GENERATION_TIMEOUT", 0.01)
    cancelled = []

    async def slow(*args):
        # 제한 시간보다 오래 대기한 뒤 취소 여부를 기록한다.
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.append(True)

    target, method = {
        "auth": (auth, "validate"),
        "facts": (facts, "fetch"),
        "generate": (generate, "generate"),
    }[stage]
    monkeypatch.setattr(target, method, slow)
    expected = "AI_UNAVAILABLE" if stage == "generate" else "UPSTREAM_UNAVAILABLE"
    code(client.post(BASE, json={"mode": "all"}), 503, expected)
    assert cancelled == [True]
    assert not game.sessions


def test_public_questions_name_the_film_by_title_and_year(setup):
    # 감독·배우·장르는 제목과 원본 개봉 연도, 개봉 연도는 인물 단서로 작품을 특정한다(T-01~T-04).
    client, _, _, facts, _, _ = setup
    session = create(client)
    texts = {q["category"]: q["text"] for q in session["questions"]}
    assert texts["director"] == '영화 "검증 영화 0"(2014)의 감독은 누구일까요?'
    assert texts["actor"] == '영화 "검증 영화 3"(2014)에 출연한 배우는 누구일까요?'
    assert texts["genre"] == '영화 "검증 영화 4"(2014)에 해당하는 장르는 무엇일까요?'
    year_question = texts["release_year"]
    assert (
        year_question.startswith('검증 감독 연출 영화 "검증 영화 2"')
        and "2014" not in year_question
    )
    assert texts["title"].startswith('"우주 탐사 중 웜홀을 통과하는 작품"')


def test_same_title_films_get_different_questions(setup):
    # 동명 영화·리메이크는 연도로 구분되고 같은 공개 질문은 만들어지지 않는다(T-06, T-07, T-13).
    client, game, _, facts, generate, _ = setup
    remake = deepcopy(facts.data.facts[0])
    remake.fact_id, remake.movie_id, remake.release_year = "fact-remake", 2000, 1984
    remake.correct_candidate_id = "correct-remake"
    for j, candidate in enumerate(remake.candidates):
        candidate.candidate_id = "correct-remake" if j == 0 else f"wrong-remake-{j}"
    facts.data.facts[0].movie_title = remake.movie_title = "듄"
    facts.data.facts[3] = remake  # two director questions about two "듄"
    session = create(client)
    director = [q["text"] for q in session["questions"] if q["category"] == "director"]
    assert sorted(director) == [
        '영화 "듄"(1984)의 감독은 누구일까요?',
        '영화 "듄"(2014)의 감독은 누구일까요?',
    ]
    remake.release_year = 2014  # same title, same year: one public question twice
    game.sessions.clear()
    code(client.post(BASE, json={"mode": "all"}), 502, "UPSTREAM_ERROR")


@pytest.mark.parametrize("field", ["credit_clue", "title"])
def test_release_year_clue_is_required_and_never_shows_an_option(setup, field):
    # 단서가 없거나 단서·제목에 보기가 보이면 출제하지 않는다(T-04, T-10).
    client, _, _, facts, generate, _ = setup
    fact = facts.data.facts[2]
    if field == "credit_clue":
        fact.credit_clue = None
        code(client.post(BASE, json={"mode": "all"}), 502, "UPSTREAM_ERROR")
        assert generate.calls == 0
    else:
        fact.credit_clue = f"{fact.candidates[0].text}년생 감독 연출"
        code(client.post(BASE, json={"mode": "all"}), 502, "UPSTREAM_ERROR")
        assert generate.calls == 3


def test_fact_contract_requires_the_release_year(setup):
    # Web·AI·Game 내부 Fact 계약: release_year 필수, 정의되지 않은 필드 거부(T-11).
    _, _, _, facts, _, _ = setup
    raw = facts.data.model_dump()
    Facts.model_validate(raw)
    missing = deepcopy(raw)
    del missing["facts"][0]["release_year"]
    extra = deepcopy(raw)
    extra["facts"][0]["poster"] = "x"
    for bad in (missing, extra):
        with pytest.raises(ValueError):
            Facts.model_validate(bad)
