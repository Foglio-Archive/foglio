"""One Kino chat: Converse tool loop with budgets, then server-side verification.

The model only picks the intent and movie ids. Every sentence the user sees is built here from
data this request fetched through Web (titles, people, dates, OTT), so no model fact reaches
the user unchecked and the text never contradicts the cards (Notion 06 §6)."""

import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app.clients import bedrock
from app.clients.web import WebClient, WebError
from app.core.config import settings
from app.services.tools import GENRES, TOOL_CONFIG, Ledger, run_tool

log = logging.getLogger("app.kino")
PROMPT_VERSION = "kino-v1"
SYSTEM_PROMPT = (Path(__file__).parent.parent / "prompts" / "kino_system.txt").read_text("utf-8")
MY_OTT, OTHER_OTT, GENERAL = 3, 2, 5
KST = timezone(timedelta(hours=9))  # no DST in Korea
MAX_SELECTED = 8
FINAL_ONLY = "도구 호출 한도에 도달했다. 이제 도구 없이 지정된 JSON만 출력하라."
# Server notes for the model (never shown to the user). Earlier assistant turns are prose built
# by the server, and the model tends to copy that form instead of the JSON contract.
FORMAT_REMINDER = (
    "[서버 안내] 인사·도움말·범위 밖 질문은 도구 없이 바로 답한다. "
    "마지막 응답은 지정된 JSON 객체 하나만 출력한다."
)
REPAIR = "[서버 안내] 응답 형식이 잘못됐다. 설명 없이 지정된 JSON 객체 하나만 출력하라."
NEED_TOOLS = (
    "[서버 안내] 이번 요청에서 도구로 확인한 영화만 쓸 수 있다. 이전 대화의 영화 ID는 확인되지 "
    "않은 것으로 본다. 필요한 도구로 먼저 찾은 뒤 지정된 JSON 객체 하나만 출력하라."
)
LOOKUP_INTENTS = ("recommend", "movie_info")
MIN_CALL_SECONDS = 3.0  # do not start a model call that cannot finish before the deadline
PARTIAL = " 일부 영화 정보를 불러오지 못했어."  # some lookups failed: fewer results

TEXT = {
    "greeting": "안녕, 영화 도우미 키노야. 보고 싶은 장르나 분위기, 궁금한 영화를 "
    "말해 주면 찾아 줄게.",
    "off_topic": "나는 영화 탐색과 추천, 영화 정보, 국내 OTT 제공 여부를 도와줄 수 있어. "
    '예를 들어 "오늘 볼 SF 영화 추천해줘"처럼 물어봐 줘.',
    "refuse": "그 요청은 도와줄 수 없어. 영화 추천이나 영화 정보가 궁금하면 말해 줘.",
    "upcoming": "곧 개봉하는 영화는 홈의 '개봉을 기다리는 영화'에서 국내 개봉일과 D-day로 "
    "확인할 수 있어. 특정 영화가 궁금하면 제목으로 물어봐 줘.",
    "not_found": "말한 영화를 찾지 못했어. 제목을 다시 확인해 줄래?",
    "unclear": "요청을 정확히 이해하지 못했어. 장르나 영화 제목을 넣어 다시 물어봐 줘.",
    "none": "조건에 맞는 영화를 찾지 못했어. 장르나 조건을 바꿔서 다시 물어봐 줘.",
    "none_my_ott": "구독 중인 OTT에서 조건에 맞는 영화를 찾지 못했어. 다른 OTT까지 넓혀 볼까?",
}
FIELDS = ("director", "cast", "runtime", "release", "genres", "overview", "providers", "rating")


class ChatFailure(Exception):
    """Ends the stream with an SSE error event (never followed by done)."""

    def __init__(self, code: str, message: str, retryable: bool) -> None:
        super().__init__(code)
        self.code, self.message, self.retryable = code, message, retryable


UNAVAILABLE = ("AI_UNAVAILABLE", "잠시 후 다시 시도해 줘.", True)
WEB_DOWN = ("UPSTREAM_UNAVAILABLE", "영화 정보를 불러오지 못했어. 잠시 후 다시 시도해 줘.", True)
TIMEOUT = ("AI_UNAVAILABLE", "응답 시간이 초과됐어. 잠시 후 다시 시도해 줘.", True)


class Cancelled(Exception):
    """The client went away: stop before the next Web or model call."""


class Pick(BaseModel):
    model_config = ConfigDict(extra="ignore")
    movie_id: int
    reason_code: str = "genre_match"


class Answer(BaseModel):
    """The model's final JSON. Unknown keys are ignored; nothing in it is trusted as fact."""

    model_config = ConfigDict(extra="ignore")
    intent: Literal["greeting", "recommend", "movie_info", "upcoming", "off_topic", "refuse"]
    movie_id: int | None = None
    fields: list[str] = []
    selected_movies: list[Pick] = []
    genre_ids: list[int] = []
    only_my_ott: bool = False
    include_watched: bool = False


@dataclass
class Outcome:
    text: str
    items: list[dict] | None  # None: no movies event


@dataclass
class Chat:
    web: WebClient
    session: str
    request_id: str
    deadline: float
    cancel: threading.Event
    model_calls: int = 0
    tool_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    discarded: int = 0
    repairs: int = 0
    verify_calls: int = 0  # Web queries the server makes itself (OTT checks, details, upcoming)

    def check(self, seconds: float = 0.0) -> None:
        """Before every Web or model call: past the deadline (also when the stream already gave
        up on it) nothing new starts; a client that left stops the work too."""
        if self.deadline - time.monotonic() < seconds:
            raise ChatFailure(*TIMEOUT)
        if self.cancel.is_set():
            raise Cancelled()

    def server_query(self, body: dict) -> dict:
        """A Web query the server makes (not a model tool); raises WebError as is."""
        self.check()
        self.verify_calls += 1
        return self.web.query(self.session, self.request_id, self.deadline, body)

    def web_call(self, fn, *args):
        self.check()
        try:
            return fn(self.session, self.request_id, self.deadline, *args)
        except WebError as exc:
            raise web_failure(exc) from None


def web_failure(exc: WebError) -> ChatFailure:
    if exc.status == 401:
        return ChatFailure("AUTH_REQUIRED", "로그인이 필요해.", False)
    if exc.status == 409:
        return ChatFailure("ONBOARDING_REQUIRED", "초기 설정을 먼저 완료해 줘.", False)
    return ChatFailure(*WEB_DOWN)


# --- conversation ---------------------------------------------------------------------------


def converse_messages(history: list[dict]) -> list[dict]:
    """Client messages -> Converse turns: text only, starting with user, roles alternating
    (consecutive same-role turns are joined). Earlier assistant text is context, not fact."""
    turns: list[dict] = []
    for message in history:
        if not turns and message["role"] != "user":
            continue
        if turns and turns[-1]["role"] == message["role"]:
            turns[-1]["content"][0]["text"] += "\n" + message["content"]
        else:
            turns.append({"role": message["role"], "content": [{"text": message["content"]}]})
    return turns


def context_prompt(ctx: dict) -> str:
    """Only what the model needs: genre names, OTT codes, counts. No ids, email or nickname."""
    prefs = ctx["preferences"]
    genres = ", ".join(GENRES.get(g, str(g)) for g in prefs["genre_ids"]) or "없음"
    otts = ", ".join(prefs["provider_codes"]) or "미설정"
    return (
        "[서버가 확인한 현재 사용자 정보]\n"
        f"선호 장르: {genres}\n구독 OTT 코드: {otts}\n"
        f"관람 기록 수: {len(ctx['watched_movie_ids'])}편 (관람 여부는 도구 결과의 watched로 확인)"
    )


_JSON = re.compile(r"\{.*\}", re.S)


def parse_answer(text: str) -> Answer | None:
    match = _JSON.search(text or "")
    if not match:
        return None
    try:
        return Answer.model_validate(json.loads(match.group(0)))
    except (ValueError, ValidationError):
        return None


def tool_loop(chat: Chat, ledger: Ledger, messages: list[dict], system: list[dict]) -> str | None:
    """Converse until a final (non tool_use) turn. Budgets count every requested tool use
    (parallel, invalid or failed ones too); past the budget a tool is answered with an error
    result instead of running. Returns the final text, or None when the model never finished."""
    while chat.model_calls < settings.kino_max_model_calls:
        chat.check(MIN_CALL_SECONDS)
        try:
            response = bedrock.converse(messages, system, TOOL_CONFIG)
        except bedrock.BedrockError as exc:
            log.warning("bedrock error request_id=%s code=%s", chat.request_id, exc)
            raise ChatFailure(*UNAVAILABLE) from None
        chat.model_calls += 1
        usage = response.get("usage") or {}
        chat.input_tokens += int(usage.get("inputTokens") or 0)
        chat.output_tokens += int(usage.get("outputTokens") or 0)
        message = (response.get("output") or {}).get("message") or {}
        blocks = message.get("content") if isinstance(message.get("content"), list) else []
        uses = [b["toolUse"] for b in blocks if isinstance(b, dict) and "toolUse" in b]
        if response.get("stopReason") != "tool_use" or not uses:
            return "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
        messages.append({"role": "assistant", "content": blocks})
        results = []
        for use in uses:
            use_id = str(use.get("toolUseId", ""))
            if chat.tool_calls >= settings.kino_max_tool_calls:
                result, status = {"error": "도구 호출 한도 초과로 실행하지 않았다."}, "error"
            else:
                chat.tool_calls += 1
                chat.check()
                try:
                    result, status = run_tool(chat.web, chat.session, chat.request_id,
                                              chat.deadline, ledger, use.get("name"),
                                              use.get("input"))  # fmt: skip
                except WebError as exc:
                    raise web_failure(exc) from None
            results.append(
                {
                    "toolResult": {
                        "toolUseId": use_id,
                        "content": [{"json": result}],
                        "status": status,
                    }
                }
            )
        out_of_tools = chat.tool_calls >= settings.kino_max_tool_calls
        if out_of_tools or chat.model_calls >= settings.kino_max_model_calls - 1:
            results.append({"text": FINAL_ONLY})
        messages.append({"role": "user", "content": results})
    return None


# --- verification and text ------------------------------------------------------------------


def providers_of(chat: Chat, ledger: Ledger, movie_id: int) -> dict:
    if movie_id not in ledger.providers:
        try:
            body = chat.server_query({"action": "providers", "movie_id": movie_id})
        except WebError as exc:
            if exc.status in (401, 409):
                raise web_failure(exc) from None
            body = {"movie_id": movie_id, "providers": [], "providers_status": "unavailable"}
        ledger.providers[movie_id] = body
    return ledger.providers[movie_id]


def genre_names(ids) -> str:
    return ", ".join(GENRES[g] for g in ids if g in GENRES)


def reason_for(pick: Pick, movie: dict, wanted: list[int], liked: list[int]) -> str:
    """Server template from verified genres only (the model's own words are never shown)."""
    own = movie["genre_ids"]
    if pick.reason_code == "preference_match" and set(own) & set(liked):
        return (
            f"좋아하는 {genre_names([g for g in own if g in liked][:2])} 장르와 잘 맞는 작품이야."
        )
    if set(own) & set(wanted):
        return f"{genre_names([g for g in own if g in wanted][:2])} 장르 작품이야."
    names = genre_names(own[:2])
    return (
        f"{names} 장르 작품으로, 요청한 조건에 맞춰 골랐어."
        if names
        else "요청한 조건에 맞춰 골랐어."
    )


def recommend(chat: Chat, ledger: Ledger, ctx: dict, answer: Answer) -> Outcome:
    subscribed = set(ctx["preferences"]["provider_codes"])
    liked = ctx["preferences"]["genre_ids"]
    wanted = [g for g in answer.genre_ids if g in GENRES]
    picks, seen = [], set()
    for pick in answer.selected_movies[:20]:
        # Only the capped, recommendable stores: an invented id, one from an earlier turn, a
        # low-quality or past-the-cap title (also via details) is never a card.
        seen_before = pick.movie_id in seen
        movie = None if seen_before else ledger.card_movie(pick.movie_id, answer.include_watched)
        seen.add(pick.movie_id)
        if (
            movie is None
            or (movie["watched"] and not answer.include_watched)
            or (wanted and not set(movie["genre_ids"]) & set(wanted))
        ):
            chat.discarded += 1
            continue
        picks.append((pick, movie))
    picks = picks[:MAX_SELECTED]

    items, unverified, checked = [], 0, 0
    limits = {"my_ott": MY_OTT, "other_ott": 0 if answer.only_my_ott else OTHER_OTT}
    if not subscribed:
        limits = {"general": GENERAL}
    for pick, movie in picks:
        if all(sum(i["category"] == c for i in items) >= n for c, n in limits.items()):
            break
        body = providers_of(chat, ledger, movie["id"])
        checked += 1
        # Only catalog-mapped KR providers (code set): unmapped ones are unverified.
        offers = [p for p in body["providers"] if p["code"]]
        flatrate = [p for p in offers if "flatrate" in p["types"]]
        if not subscribed:
            category, suffix = "general", ""
        elif body["providers_status"] == "unavailable":
            unverified += 1  # unknown is not "none": never put into an OTT group
            continue
        elif mine := [p for p in flatrate if p["subscribed"]]:
            category, suffix = "my_ott", f" 구독 중인 {mine[0]['name']}에서 볼 수 있어."
        elif flatrate:
            category, suffix = "other_ott", f" {flatrate[0]['name']}에서 구독으로 볼 수 있어."
        else:
            continue  # rent/buy only or not offered in Korea
        if sum(i["category"] == category for i in items) >= limits.get(category, 0):
            continue
        items.append({
            "movie": movie,
            "providers": offers,
            "reason": reason_for(pick, movie, wanted, liked) + suffix,
            "category": category,
        })  # fmt: skip

    partial = PARTIAL if ledger.failed else ""
    if not items:
        if unverified and unverified == checked:
            raise ChatFailure(*WEB_DOWN)  # no OTT could be checked: unknown, not "none"
        text = TEXT["none_my_ott"] if subscribed and answer.only_my_ott else TEXT["none"]
        if unverified:
            text += " 일부 작품은 OTT 정보를 확인하지 못해 제외했어."
        return Outcome(text + partial, None)
    mine = sum(i["category"] == "my_ott" for i in items)
    other = sum(i["category"] == "other_ott" for i in items)
    if not subscribed:
        text = (f"조건에 맞는 영화 {len(items)}편을 골랐어. 구독 OTT를 설정하면 "
                "내 OTT에서 볼 수 있는 작품 위주로 추천해 줄게.")  # fmt: skip
    else:
        parts = [f"구독 중인 OTT에서 볼 수 있는 영화 {mine}편"] if mine else []
        parts += [f"다른 OTT에서 볼 수 있는 영화 {other}편"] if other else []
        text = f"{', '.join(parts)}을 골랐어. OTT 제공 정보는 바뀔 수 있으니 보기 전에 확인해 줘."
    if unverified:
        text += " 일부 작품은 OTT 정보를 확인하지 못해 제외했어."
    return Outcome(text + partial, items)


def movie_info(chat: Chat, ledger: Ledger, answer: Answer) -> Outcome:
    movie_id = answer.movie_id
    if movie_id in ledger.failed_ids and movie_id not in ledger.details:
        raise ChatFailure(*WEB_DOWN)  # the detail lookup failed: unknown, not "not found"
    if movie_id is None or not ledger.known(movie_id):
        return Outcome(TEXT["not_found"], None)  # an id the request never looked up
    if movie_id not in ledger.details:
        try:
            ledger.details[movie_id] = chat.server_query({"action": "detail", "movie_id": movie_id})
        except WebError as exc:
            if exc.status == 404:
                return Outcome(TEXT["not_found"], None)  # a real 404
            raise web_failure(exc) from None
    movie = ledger.details[movie_id]["movie"]
    asked = [f for f in answer.fields if f in FIELDS] or [
        "director",
        "release",
        "runtime",
        "genres",
    ]
    year = f"({movie['release_year']})" if movie["release_year"] else ""
    lines = [f"「{movie['title']}」{year} 정보야."]
    for name in dict.fromkeys(asked):
        lines.append(fact_line(chat, ledger, movie, name))
    return Outcome("\n".join(line for line in lines if line), None)


def fact_line(chat: Chat, ledger: Ledger, movie: dict, name: str) -> str:
    none = "확인된 정보가 없어"
    if name == "director":
        return f"- 감독: {', '.join(p['name'] for p in movie['directors']) or none}"
    if name == "cast":
        return f"- 주요 출연: {', '.join(p['name'] for p in movie['cast'][:5]) or none}"
    if name == "runtime":
        minutes = movie["runtime_minutes"]
        return f"- 러닝타임: {f'{minutes}분' if minutes else none}"
    if name == "release":
        kr = f" (국내 개봉 {movie['kr_release_date']})" if movie["kr_release_date"] else ""
        return f"- 개봉일: {movie['release_date'] or none}{kr}"
    if name == "genres":
        return f"- 장르: {', '.join(g['name'] for g in movie['genres']) or none}"
    if name == "overview":
        text = movie["overview"]
        return (
            f"- 줄거리: {text[:300] + ('…' if len(text) > 300 else '')}"
            if text
            else f"- 줄거리: {none}"
        )
    if name == "rating":
        if movie["rating"] is None:
            return "- 평점: 아직 평가가 충분하지 않아"
        return f"- TMDB 평점: 5점 만점에 {movie['rating']}점 (투표 {movie['vote_count']}건)"
    body = providers_of(chat, ledger, movie["id"])  # providers
    if body["providers_status"] == "unavailable":
        return "- 국내 OTT: 지금은 제공 정보를 확인할 수 없어"
    flat = [p["name"] for p in body["providers"] if "flatrate" in p["types"] and p["code"]]
    if flat:
        return (f"- 국내 구독형 OTT: {', '.join(flat)} (제공 정보는 바뀔 수 있으니 "
                "보기 전에 확인해 줘)")  # fmt: skip
    rent = [p["name"] for p in body["providers"] if {"rent", "buy"} & set(p["types"])]
    if rent:
        return f"- 국내 구독형 OTT: 확인되지 않았어 (대여·구매: {', '.join(rent)})"
    return "- 국내 구독형 OTT: 확인되지 않았어"


def upcoming(chat: Chat) -> Outcome:
    """Home's upcoming rule through Web (KR theatrical date, today or later); text only."""
    try:
        body = chat.server_query({"action": "upcoming"})
    except WebError as exc:
        raise web_failure(exc) from None  # an outage is not "nothing upcoming"
    items = body["items"][:5]
    partial = " 일부 작품의 개봉일을 확인하지 못했어." if body.get("truncated") else ""
    if not items:
        text = "지금 확인되는 국내 개봉 예정작이 없어." + partial + " " + TEXT["upcoming"]
        return Outcome(text, None)
    today = datetime.now(KST).date()
    lines = ["국내 극장 개봉일 기준으로 곧 개봉하는 영화야."]
    for item in items:
        day = date.fromisoformat(item["kr_release_date"])
        left = (day - today).days
        dday = "D-day" if left == 0 else f"D-{left}"
        lines.append(f"- 「{item['movie']['title']}」 {day.month}월 {day.day}일 개봉 ({dday})")
    lines.append(
        "개봉 일정은 바뀔 수 있어. 더 많은 작품은 홈의 '개봉을 기다리는 영화'에서 볼 수 있어."
        + partial
    )
    return Outcome("\n".join(lines), None)


# --- entry point ----------------------------------------------------------------------------


def run(chat: Chat, history: list[dict]) -> Outcome:
    started = time.monotonic()
    outcome_code, cards, candidates = "ok", 0, 0
    ledger = Ledger(settings.kino_max_candidates)
    try:
        ctx = chat.web_call(chat.web.context)
        system = [{"text": SYSTEM_PROMPT}, {"text": context_prompt(ctx)}]
        messages = converse_messages(history)
        messages[-1]["content"].append({"text": FORMAT_REMINDER})
        final = tool_loop(chat, ledger, messages, system)
        answer = parse_answer(final) if final is not None else None
        note = None
        if answer is None and final is not None:
            note = REPAIR  # prose instead of the JSON object
        elif answer and answer.intent in LOOKUP_INTENTS and not (ledger.found or ledger.failed):
            note = NEED_TOOLS  # no lookup at all: ids from earlier turns are not verified
        if note and chat.model_calls < settings.kino_max_model_calls:
            chat.repairs += 1  # one repair turn, inside the same budget
            messages += [{"role": "assistant", "content": [{"text": final or "-"}]},
                         {"role": "user", "content": [{"text": note}]}]  # fmt: skip
            final = tool_loop(chat, ledger, messages, system)
            answer = parse_answer(final) if final is not None else None
        candidates = len(ledger.candidates) + len(ledger.watched)
        lookup_intent = answer is None or answer.intent in LOOKUP_INTENTS
        if ledger.failed and not ledger.found and lookup_intent:
            raise ChatFailure(*WEB_DOWN)  # nothing verified because of an outage
        if answer is None:
            outcome_code = "unparsed" if final is not None else "budget"
            outcome = Outcome(TEXT["unclear"], None)
        elif answer.intent == "recommend":
            outcome = recommend(chat, ledger, ctx, answer)
        elif answer.intent == "movie_info":
            outcome = movie_info(chat, ledger, answer)
        elif answer.intent == "upcoming":
            outcome = upcoming(chat)
        else:
            outcome = Outcome(TEXT[answer.intent], None)
        cards = len(outcome.items or [])
        chat.check()  # a result finished after the deadline (or a left client) is dropped
        return outcome
    except ChatFailure as failure:
        outcome_code = "timeout" if failure.message == TIMEOUT[1] else failure.code
        raise
    except Cancelled:
        outcome_code = "cancelled"
        raise
    finally:
        # One line per chat: counts and timings only (no message text, prompt or tool data).
        log.info(
            "kino request_id=%s model=%s prompt=%s outcome=%s model_calls=%d tool_calls=%d "
            "verify_calls=%d lookup_failures=%d input_tokens=%d output_tokens=%d candidates=%d "
            "discarded=%d cards=%d repairs=%d seconds=%.2f",
            chat.request_id, settings.bedrock_model_id, PROMPT_VERSION, outcome_code,
            chat.model_calls, chat.tool_calls, chat.verify_calls, ledger.failed,
            chat.input_tokens, chat.output_tokens, candidates, chat.discarded, cards,
            chat.repairs, time.monotonic() - started,
        )  # fmt: skip
