"""FGL-10-B: POST /internal/quiz/generate (Game only, no user, one model call)."""

import copy
import json
import threading

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import chat as chat_api
from app.clients.bedrock import BedrockError
from app.core.config import settings
from app.core.limits import ChatLimiter
from app.main import app
from app.services import quiz
from tests.conftest import ask, final, wait_for

GAME = {"X-Foglio-Game-Token": "game-ai-secret"}
PATH = "/internal/quiz/generate"


def fact(n: int, category: str, movie_id: int, title: str, answer: str, wrong: list[str]):
    cands = [
        {"candidate_id": f"cand-{i:02d}", "text": t} for i, t in enumerate([answer, *wrong], 1)
    ]
    return {
        "fact_id": f"fact-{n:03d}", "movie_id": movie_id, "movie_title": title,
        "release_year": 2014,
        "title_clue": f"{wrong[0]}와 무관한 단서 {n}" if category == "title" else None,
        "credit_clue": "검증 감독 연출" if category == "release_year" else None,
        "genre_ids": [878], "category": category, "correct_candidate_id": "cand-01",
        "candidates": cands, "explanation": f"해설 {n}",
    }  # fmt: skip


FACTS = [
    fact(1, "director", 157336, "인터스텔라", "크리스토퍼 놀란",
         ["드니 빌뇌브", "리들리 스콧", "조스 웨던"]),
    fact(2, "actor", 438631, "듄", "티모시 샬라메", ["키아누 리브스", "샌드라 블록", "존 허트"]),
    fact(3, "release_year", 348, "에이리언", "1979년", ["1980년", "1977년", "1982년"]),
    fact(4, "genre", 603, "매트릭스", "액션", ["로맨스", "음악", "서부"]),
    fact(5, "title", 335984, "블레이드 러너 2049", "블레이드 러너 2049",
         ["듄", "그래비티", "고질라"]),
    fact(6, "director", 49047, "그래비티", "알폰소 쿠아론",
         ["가렛 에드워즈", "봉준호", "라나 워쇼스키"]),
]  # fmt: skip


def question(f: dict, text: str | None = None) -> dict:
    """What the model writes: fact, wording, option order, answer id."""
    return {
        "fact_id": f["fact_id"], "text": text or f"{f['fact_id']}에 관한 질문은 무엇일까요?",
        "options": [c["candidate_id"] for c in reversed(f["candidates"])],
        "correct_candidate_id": f["correct_candidate_id"],
    }  # fmt: skip


def expected(f: dict, text: str | None = None) -> dict:
    """What Game receives: the verified fact data in the model's option order."""
    return {
        "fact_id": f["fact_id"], "movie_id": f["movie_id"], "category": f["category"],
        "text": text or f"{f['fact_id']}에 관한 질문은 무엇일까요?",
        "options": list(reversed(copy.deepcopy(f["candidates"]))),
        "correct_candidate_id": f["correct_candidate_id"], "explanation": f["explanation"],
    }  # fmt: skip


def generated(questions) -> dict:
    return final({"questions": questions})


def valid() -> list[dict]:
    return [question(f) for f in FACTS[:5]]


@pytest.fixture(autouse=True)
def game_token(monkeypatch):
    monkeypatch.setattr(settings, "game_ai_internal_token", SecretStr("game-ai-secret"))


@pytest.fixture
def game(model):
    return TestClient(app)


def post(game, body=None, headers=GAME):
    return game.post(PATH, json=body or {"facts": FACTS, "count": 5}, headers=headers)


def test_five_verified_questions(game, model):
    model.script = [generated(valid())]
    res = post(game)
    assert res.status_code == 200
    assert res.json() == {"questions": [expected(f) for f in FACTS[:5]]}
    assert model.options == [{"feature": "quiz", "temperature": 0.2, "max_tokens": 2048}]
    messages, system, tool_config = model.calls[0]
    assert tool_config is None and system == [{"text": quiz.SYSTEM_PROMPT}]
    sent = json.loads(messages[0]["content"][0]["text"])
    assert sent["count"] == 5 and [f["fact_id"] for f in sent["facts"]] == [
        f["fact_id"] for f in FACTS
    ]
    assert "genre_ids" not in sent["facts"][0]  # only what the questions need


@pytest.mark.parametrize(
    "headers", [{}, {"X-Foglio-Game-Token": "wrong"}, {"X-Foglio-AI-Token": "game-ai-secret"},
                {"Authorization": "Bearer game-ai-secret"}],
    ids=["none", "wrong", "ai-header", "bearer"],
)  # fmt: skip
def test_only_games_ai_token(game, model, headers):
    res = game.post(PATH, json={"bad": "body"}, headers=headers)  # checked before the body
    assert (res.status_code, res.json()["error"]["code"]) == (403, "INTERNAL_FORBIDDEN")
    assert model.calls == []


def test_unset_secret_refuses_everyone(game, model, monkeypatch):
    monkeypatch.setattr(settings, "game_ai_internal_token", SecretStr(""))
    assert post(game, headers={"X-Foglio-Game-Token": ""}).status_code == 403


def test_web_and_game_tokens_are_separate(game, model, monkeypatch):
    monkeypatch.setattr(settings, "ai_web_internal_token", SecretStr("ai-web-secret"))
    assert post(game, headers={"X-Foglio-Game-Token": "ai-web-secret"}).status_code == 403


def tamper(q: list[dict], index: int, **change) -> list[dict]:
    q = copy.deepcopy(q)
    q[index].update(change)
    return q


def bad_option(q, option):
    q = copy.deepcopy(q)
    q[0]["options"][1] = option
    return q


@pytest.mark.parametrize(
    "questions",
    [valid()[:4], valid() + [question(FACTS[5])],
     tamper(valid(), 0, options=["cand-01", "cand-02", "cand-03"]),
     tamper(valid(), 0, fact_id="fact-999"),
     tamper(valid(), 0, movie_id=1),
     tamper(valid(), 0, category="actor"),
     tamper(valid(), 0, correct_candidate_id="cand-02"),
     bad_option(valid(), "cand-09"),
     bad_option(valid(), "cand-01"),
     [question(FACTS[0]), question(FACTS[0])] + valid()[2:],
     tamper(valid(), 1, text=valid()[0]["text"]),
     tamper(valid(), 0, text="크리스토퍼 놀란이 감독한 영화는?"),
     tamper(valid(), 0, text="")],
    ids=["4-questions", "6-questions", "3-options", "fact-id", "movie-id", "category",
         "answer", "unknown-option", "repeated-option", "same-fact", "same-question",
         "answer-in-question", "empty-question"],
)  # fmt: skip
def test_tampered_output_is_rejected(game, model, questions):
    model.script = [generated(questions)]
    res = post(game)
    assert (res.status_code, res.json()["error"]["code"]) == (502, "UPSTREAM_ERROR")
    assert len(model.calls) == 1  # no retry here: Game regenerates (at most 2 more)


@pytest.mark.parametrize("text", ["퀴즈입니다", "{not json", '{"questions": "x"}', ""])
def test_unparsable_output(game, model, text):
    model.script = [final(text)]
    assert post(game).status_code == 502


def test_same_movie_same_category_twice(game, model):
    twin = dict(FACTS[5], movie_id=FACTS[0]["movie_id"])  # director of the same film again
    model.script = [generated([question(FACTS[0]), question(twin)] + valid()[1:4])]
    res = post(game, {"facts": [*FACTS[:5], twin], "count": 5})
    assert res.status_code == 502  # Game's template would ask the same question twice


@pytest.mark.parametrize(
    "body",
    [{"facts": FACTS[:4], "count": 5}, {"facts": FACTS, "count": 4},
     {"facts": FACTS, "count": 5, "user_id": "x"},
     {"facts": [dict(FACTS[0], correct_candidate_id="cand-09")] + FACTS[1:], "count": 5},
     {"facts": [FACTS[0], FACTS[0]] + FACTS[1:4], "count": 5},
     {"facts": [dict(FACTS[0], category="plot")] + FACTS[1:], "count": 5}],
    ids=["4-facts", "count-4", "extra", "answer-not-a-candidate", "dup-fact", "category"],
)  # fmt: skip
def test_bad_requests(game, model, body):
    res = post(game, body)
    assert (res.status_code, res.json()["error"]["code"]) == (422, "VALIDATION_ERROR")
    assert model.calls == []


def test_bedrock_failure(game, model):
    model.script = [BedrockError("ThrottlingException")]
    res = post(game)
    assert (res.status_code, res.json()["error"]["code"]) == (503, "AI_UNAVAILABLE")


def test_deadline_and_slot(events, game, model, limiter, monkeypatch):
    monkeypatch.setattr(settings, "quiz_deadline_seconds", 3.3)  # just enough to start a call
    gate = events()

    def slow(_):
        gate.wait(10)
        return generated(valid())

    model.script = [slow]
    res = post(game)
    assert (res.status_code, res.json()["error"]["code"]) == (503, "AI_UNAVAILABLE")
    assert limiter.sizes()[2] == 1  # the call is still running: its service slot is kept
    gate.set()
    wait_for(lambda: limiter.sizes()[2] == 0)


def test_shares_the_service_limit_with_chat(events, game, client, model, monkeypatch):
    one = ChatLimiter(10, 1, 1)
    monkeypatch.setattr(chat_api, "limiter", one)
    gate, entered = events(), events()

    def slow(_):
        entered.set()
        gate.wait(10)
        return generated(valid())

    model.script = [slow]
    worker = threading.Thread(target=post, args=(game,))
    worker.start()
    assert entered.wait(5)
    res, _ = ask(client, "안녕")  # the only service slot is the quiz's
    assert res.status_code == 429
    busy = post(game)
    assert (busy.status_code, busy.json()["error"]["code"]) == (503, "AI_UNAVAILABLE")
    assert int(busy.headers["Retry-After"]) >= 1
    gate.set()
    worker.join(5)
    wait_for(lambda: one.sizes()[2] == 0)
    assert one.sizes() == (0, 0, 0)  # no made-up user was ever counted


def test_echoed_texts_are_never_trusted(game, model):
    # The model once rewrote the TMDB title "아더 마미" as "아터 마미"; it no longer types any
    # option or explanation: whatever it echoes, Game gets the verified fact text.
    echoed = valid()
    echoed[0]["options"] = [{"candidate_id": c["candidate_id"], "text": c["text"] + "!"}
                            for c in reversed(FACTS[0]["candidates"])]  # fmt: skip
    echoed[0]["explanation"] = "모델이 바꾼 해설"
    echoed[1]["movie_id"], echoed[1]["category"] = FACTS[1]["movie_id"], FACTS[1]["category"]
    model.script = [generated(echoed)]
    res = post(game)
    assert res.status_code == 200
    assert res.json() == {"questions": [expected(f) for f in FACTS[:5]]}


WEB_FACT_KEYS = {
    "fact_id",
    "movie_id",
    "movie_title",
    "release_year",
    "title_clue",
    "credit_clue",
    "genre_ids",
    "category",
    "correct_candidate_id",
    "candidates",
    "explanation",
}  # fmt: skip  (Web tests/test_quiz_facts.py FACT_KEYS, Game Fact)


def test_fact_contract_matches_web_and_game(game, model):  # T-11
    assert set(quiz.Fact.model_fields) == WEB_FACT_KEYS
    missing = [dict(f) for f in FACTS]
    del missing[0]["release_year"]
    res = post(game, {"facts": missing, "count": 5})
    assert (res.status_code, res.json()["error"]["code"]) == (422, "VALIDATION_ERROR")
    model.script = [generated(valid())]
    assert post(game).status_code == 200
    sent = json.loads(model.calls[0][0][0]["content"][0]["text"])["facts"]
    assert {f["fact_id"]: (f["release_year"], f["credit_clue"]) for f in sent}["fact-003"] == (
        2014, "검증 감독 연출")  # fmt: skip
