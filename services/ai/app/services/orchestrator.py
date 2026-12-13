"""One Kino chat: Converse tool loop with budgets, then server-side verification.

The model only picks the intent and movie ids. Every sentence the user sees is built here from
data this request fetched through Web (titles, people, dates, OTT), so no model fact reaches
the user unchecked and the text never contradicts the cards (Notion 06 §6)."""

import json
import logging
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from app.clients import llm
from app.clients.web import WebClient, WebError
from app.core.config import settings
from app.services.tools import GENRES, TOOL_CONFIG, Ledger, conflict_cues, run_tool

log = logging.getLogger("app.kino")
PROMPT_VERSION = "kino-v6"
SYSTEM_PROMPT = (Path(__file__).parent.parent / "prompts" / "kino_system.txt").read_text("utf-8")
MY_OTT, OTHER_OTT, GENERAL = 3, 2, 5
ELSEWHERE = 5  # a person's titles that no KR subscription OTT carries (asked by name)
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
NOT_A_GREETING = (
    "[서버 안내] 이번 메시지는 영화 추천 요청이다. 인사로 답하지 말고, 도구로 후보를 찾은 뒤 "
    "intent recommend의 지정된 JSON 객체 하나만 출력하라."
)
# ponytail: words that make a message a recommendation request, used only to repair a greeting
# reading with no lookup (R3 live: Nova 2 Lite answered "넷플릭스에서 볼 수 있는 영화" with a
# greeting after an empty turn). A refusal is never second-guessed.
_WANTS_MOVIES = re.compile(r"추천|볼\s*(만한|수\s*있는)|골라|찾아|말고\s*다른|다른\s*(거|걸|영화)")
LOOKUP_INTENTS = ("recommend", "movie_info")
PERSON_LIST = (
    "[서버 안내] 이번 메시지는 인물이 나온 영화 목록을 묻는다. "
    "같은 이름의 영화 한 편을 설명하지 말고, search_person_movies 결과에서 골라 "
    "intent recommend의 지정된 JSON 객체 하나만 출력하라."
)
# ponytail: words that ask for a person's films, used only to repair a movie_info answer after a
# person search ("메시 나온 영화" read as the 2014 documentary 「메시」).
_PERSON_FILMS = re.compile(r"나온|나오는|출연|필모|작품|영화들|찍은|연출한")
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
    "none_other_ott": "구독하지 않은 다른 OTT에서 조건에 맞는 영화를 찾지 못했어.",
    "none_provider": "요청한 OTT에서 구독으로 볼 수 있는 영화를 찾지 못했어. "
    "다른 OTT까지 넓혀 볼까?",
    "unverified_provider": "쿠팡플레이는 아직 제공 정보를 확인할 수 없어서 추천하지 못해. "
    "다른 OTT나 내 OTT 기준으로 찾아 줄까?",
    "none_mood": "요청한 분위기에 맞다고 확인할 만한 영화를 찾지 못했어. 분위기를 조금 넓히거나 "
    "장르를 함께 말해 주면 다시 찾아 볼게.",
}
MOOD_NOTE = " 분위기는 줄거리를 바탕으로 짐작한 거라 실제 느낌과 다를 수 있어."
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


# Mood ids the model may use (R2). The label is the server's wording in a reason; a mood is the
# model's reading of the overview, never a verified fact about the film.
MOODS = {
    "calm": "잔잔한 이야기", "lyrical": "서정적인 분위기", "warm": "따뜻한 위로",
    "light": "가볍게 볼 거리", "cerebral": "머리 쓰는 전개", "romantic": "설레는 이야기",
    "tense": "긴장감", "lingering": "긴 여운", "epic": "웅장한 이야기",
    "visual": "영상미", "gentle": "무섭지 않은 이야기",
}  # fmt: skip
UNVERIFIABLE = {"visual"}  # an overview cannot show it: never claimed in a reason
# ponytail: a fixed genre veto per mood (horror is never "calm"), not a mood classifier; the
# model's per-title relevance + grounded evidence does the real filtering.
MOOD_CONFLICTS = {"calm": {27, 28}, "lyrical": {27, 28}, "warm": {27}, "light": {27},
                  "gentle": {27}, "romantic": {27}}  # fmt: skip
# Moods an overview with conflict cues (tools.CONFLICT_CUES) can never satisfy (R2: the model
# rated prison, mafia and Holocaust dramas "calm, high").
SOFT_MOODS = {"calm", "lyrical", "warm", "gentle"}
RELEVANT = ("high", "medium")
# The model sets OTT conditions too eagerly (R2 live: only_my_ott=true for "비 오는 날 잔잔한
# 영화") and carries them between turns; settle() keeps one only when the user asked for it.
_MY_OTT = re.compile(r"내\s*(OTT|오티티|구독|서비스|플랫폼)|구독\s*(중|하는|한)", re.I)
_OTHER_OTT = re.compile(r"다른\s*(OTT|오티티|서비스|플랫폼)|구독\s*(안|하지)", re.I)
OTT_NAMES = {"netflix": r"넷플릭스|넷플|netflix", "disney_plus": r"디즈니|disney",
             "wavve": r"웨이브|wavve", "watcha": r"왓챠|watcha", "tving": r"티빙|tving",
             "apple_tv": r"애플|apple", "prime_video": r"프라임|아마존|prime"}  # fmt: skip
_UNMAPPED_OTT = re.compile(r"쿠팡|coupang", re.I)  # no verified TMDB mapping (FGL-05)
_ANY_OTT = re.compile(
    "|".join([r"OTT|오티티|구독|상관\s*없|플랫폼", _UNMAPPED_OTT.pattern, *OTT_NAMES.values()]),
    re.I,
)
# ponytail: words that show a mood was said in this message, only for moods that can contradict
# a genre; a word list, so a paraphrase of the mood is treated as not said.
MOOD_WORDS = {"calm": r"잔잔|차분|조용|편안|비\s*오는", "lyrical": r"서정|감성",
              "warm": r"따뜻|위로|힐링", "light": r"가볍|유쾌|웃기|웃긴|코믹",
              "gentle": r"무섭지\s*않|안\s*무서|자극\s*없|순한",
              "romantic": r"설레|로맨|데이트"}  # fmt: skip
# ponytail: genre words for a genre the user names (R3 live: Nova Pro left genre_ids empty for
# "감동적인 SF 영화" and a drama became a card). Ambiguous words need "영화" after them.
GENRE_NAMES = {28: r"액션", 12: r"모험", 16: r"애니", 35: r"코미디", 80: r"범죄", 99: r"다큐",
               18: r"드라마", 10751: r"가족\s*영화", 14: r"판타지", 36: r"역사\s*영화|사극",
               27: r"공포|호러", 10402: r"음악\s*영화|뮤지컬", 9648: r"미스터리|추리",
               10749: r"로맨스|멜로", 878: r"SF|에스에프|공상\s*과학", 53: r"스릴러",
               10752: r"전쟁\s*영화", 37: r"서부극|웨스턴"}  # fmt: skip
_NEGATION = r"[^\n]{0,8}?(말고|빼고|제외|없는|없이|아닌)"  # right after the named word
_ANY_GENRE = re.compile(r"장르\s*(는|은)?\s*(아무거나|상관\s*없|무관)")
_RESET = re.compile(
    r"(아까|이전|앞|지금까지)\s*(의\s*)?조건\s*(은|는|을|를)?\s*(빼|없|무시|초기화)"
)


def _known(values, allowed) -> list:
    """Model lists -> known values only, deduped (wrong types or unknown ids are dropped)."""
    if not isinstance(values, list):
        return []
    return list(dict.fromkeys(v for v in values if isinstance(v, str | int) and v in allowed))


class Pick(BaseModel):
    """One model pick. Bad optional fields become None/[] instead of failing the answer."""

    model_config = ConfigDict(extra="ignore")
    movie_id: int
    reason_code: str = "genre_match"
    relevance: str | None = None  # the model's own judgment, not the TMDB rating
    matched_moods: list[str] = []
    evidence: str | None = None  # must be a verbatim overview phrase (checked by grounded())

    @field_validator("relevance", mode="before")
    @classmethod
    def _relevance(cls, value):
        return value if value in ("high", "medium", "low") else None

    @field_validator("matched_moods", mode="before")
    @classmethod
    def _moods(cls, value):
        return _known(value, MOODS)[:3]

    @field_validator("evidence", mode="before")
    @classmethod
    def _evidence(cls, value):
        return value if isinstance(value, str) and len(value) <= 200 else None


class Answer(BaseModel):
    """The model's final JSON. Unknown keys are ignored; nothing in it is trusted as fact."""

    model_config = ConfigDict(extra="ignore")
    intent: Literal["greeting", "recommend", "movie_info", "upcoming", "off_topic", "refuse"]
    movie_id: int | None = None
    fields: list[str] = []
    selected_movies: list[Pick] = []
    genre_ids: list[int] = []
    excluded_genre_ids: list[int] = []
    moods: list[str] = []
    theme_request: bool = False  # a subject/situation was asked: picks need evidence too
    exclude_previous: bool = False  # "not the ones you just showed"
    only_my_ott: bool = False
    only_other_ott: bool = False  # only OTTs the user does not subscribe to
    provider_codes: list[str] = []  # OTTs the user named ("넷플릭스에서"): every card needs one
    include_watched: bool = False

    @field_validator("selected_movies", mode="before")
    @classmethod
    def _picks(cls, value):
        """A malformed pick (no int id, not an object) is dropped, not the whole answer; a
        non-list still fails the answer (format repair, as before)."""
        if not isinstance(value, list):
            return value
        picks = []
        for raw in value:
            try:
                picks.append(Pick.model_validate(raw))
            except ValidationError:
                continue
        return picks

    @field_validator("genre_ids", "excluded_genre_ids", mode="before")
    @classmethod
    def _genres(cls, value):
        return _known(value, GENRES)

    @field_validator("moods", mode="before")
    @classmethod
    def _answer_moods(cls, value):
        return _known(value, MOODS)[:3]

    @field_validator("provider_codes", mode="before")
    @classmethod
    def _codes(cls, value):
        return _known(value, OTT_NAMES)


def settle(answer: Answer, history: list[dict]) -> Answer:
    """The answer's conditions checked against what the user said (R3). The model's flags are
    a reading of the conversation, not facts: a condition stays when this message says it, or
    when an earlier message did and this one says nothing about OTTs (a follow-up such as
    "조금 더 잔잔한 걸로"). A newly named OTT or "OTT 상관없이" replaces earlier ones."""
    said = [m["content"] for m in history if m["role"] == "user"]
    latest = said[-1] if said else ""
    reset = bool(_RESET.search(latest))  # "아까 조건은 빼고": nothing carries over
    earlier = "\n".join(said[:-1]) if not (reset or _ANY_OTT.search(latest)) else ""

    def named(pattern) -> bool:
        return bool(re.search(pattern, latest, re.I))

    def negated(pattern) -> bool:
        return bool(re.search(f"({pattern}){_NEGATION}", latest, re.I))

    def asked(pattern) -> bool:
        return (named(pattern) and not negated(pattern)) or bool(re.search(pattern, earlier, re.I))

    # Genres: one named in this message replaces the model's ("이번에는 액션으로"), a negated
    # one is excluded ("공포 영화 빼고"); otherwise the model's stay (a follow-up).
    said_genres = [g for g, p in GENRE_NAMES.items() if named(p) and not negated(p)]
    excluded = answer.excluded_genre_ids + [g for g, p in GENRE_NAMES.items() if negated(p)]
    if _ANY_GENRE.search(latest):
        genres = []
    elif said_genres or reset:
        genres = said_genres
    else:
        genres = answer.genre_ids
    # A mood that contradicts an asked genre stays only when this message says it ("잔잔한
    # 액션"); otherwise it was carried over (R2 live: "calm" kept for "이번에는 액션 영화").
    moods = [m for m in answer.moods
             if (not MOOD_CONFLICTS.get(m, set()) & set(genres) and not (reset and m in MOOD_WORDS))
             or (m in MOOD_WORDS and named(MOOD_WORDS[m]))]  # fmt: skip
    only_mine = answer.only_my_ott and asked(_MY_OTT.pattern)
    return answer.model_copy(update={
        "genre_ids": genres,
        "excluded_genre_ids": list(dict.fromkeys(g for g in excluded if g not in genres)),
        "moods": moods,
        "only_my_ott": only_mine,
        "only_other_ott": answer.only_other_ott and not only_mine and asked(_OTHER_OTT.pattern),
        # The model's codes the user named, plus OTTs this message names that it left out.
        "provider_codes": list(dict.fromkeys(
            [c for c in answer.provider_codes if asked(OTT_NAMES[c])]
            + [c for c, p in OTT_NAMES.items() if named(p) and not negated(p)]
        )),
    })  # fmt: skip


@dataclass
class Outcome:
    text: str
    items: list[dict] | None  # None: no movies event
    no_offer: bool = False  # mood/subject picks existed, none is on a fitting KR subscription OTT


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
    cached_tokens: int = 0  # input read from the provider's prompt cache (OpenAI)
    reasoning_tokens: int = 0  # part of output_tokens (OpenAI)
    discarded: int = 0
    repairs: int = 0
    reselects: int = 0  # R2: every mood/subject pick was dropped, the model chose again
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
    favorites = ", ".join(_artist(a) for a in ctx.get("favorite_artists", [])[:10]) or "없음"
    frequent = ", ".join(
        f"{_artist(a)} {a.get('watched_count', 0)}편"
        for a in (ctx.get("report") or {}).get("top_artists", [])[:5]
    ) or "없음"  # fmt: skip
    return (
        "[서버가 확인한 현재 사용자 정보]\n"
        f"선호 장르: {genres}\n구독 OTT 코드: {otts}\n"
        f"관람 기록 수: {len(ctx['watched_movie_ids'])}편 "
        "(관람 여부는 도구 결과의 watched로 확인)\n"
        f"좋아하는 아티스트(직접 등록): {favorites}\n"
        f"자주 본 아티스트(관람 기록): {frequent}"
    )


ROLE_NAMES = {"director": "감독", "actor": "배우"}


def _artist(a: dict) -> str:
    roles = "·".join(ROLE_NAMES.get(r, "기타") for r in a.get("roles", [])) or "기타"
    return f"{a['name']}({roles})"


_JSON = re.compile(r"\{.*\}", re.S)
# Nova Pro writes its reasoning as <thinking>…</thinking> next to the output (R3 live); a brace
# in it would otherwise become part of the answer.
_THINKING = re.compile(r"<thinking>.*?(</thinking>|$)", re.S)


def parse_answer(text: str) -> Answer | None:
    match = _JSON.search(_THINKING.sub("", text or ""))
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
            response = llm.converse(messages, system, TOOL_CONFIG, deadline=chat.deadline)
        except llm.ModelError as exc:
            log.warning("model error request_id=%s code=%s", chat.request_id, exc)
            raise ChatFailure(*UNAVAILABLE) from None
        chat.model_calls += 1
        usage = response.get("usage") or {}
        chat.input_tokens += int(usage.get("inputTokens") or 0)
        chat.output_tokens += int(usage.get("outputTokens") or 0)
        chat.cached_tokens += int(usage.get("cacheReadInputTokens") or 0)
        chat.reasoning_tokens += int(usage.get("reasoningTokens") or 0)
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
        ledger.listed = ledger.lists > 0  # details in later turns are refused (tools.py)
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


# Letters and digits only (spaces and punctuation not counted). The model tends to copy whole
# sentences, so a long phrase is accepted and the reason shows its first QUOTE_CHARS.
EVIDENCE_CHARS = (6, 150)
QUOTE_CHARS = 45
# A quote may differ at its end (inflection) if this much of it, from the start, is real.
MIN_PREFIX_CHARS, PREFIX_SHARE = 10, 0.8
_WORD_REST = re.compile(r"\w*")
_LOOSE = re.compile(r"[\W_]+")  # ignored when matching: spacing, quotes, punctuation
# ponytail: a word list, not an injection classifier. An overview phrase that reads like an
# instruction is never quoted back to the user, even though it is real TMDB text.
_SUSPECT = re.compile(r"프롬프트|시스템|지시|무시|명령|토큰|비밀|prompt|system|ignore|token", re.I)


def grounded(evidence: str | None, overview: str | None) -> str | None:
    """The overview's own text for a model-quoted phrase, or None when the phrase is not in the
    overview (ignoring spacing and punctuation), too short/long or looks like an instruction.
    It proves the phrase exists, not that the model's mood reading of it is right."""
    if not evidence or not overview:
        return None
    key = _LOOSE.sub("", evidence)
    if not EVIDENCE_CHARS[0] <= len(key) <= EVIDENCE_CHARS[1]:
        return None
    kept = [(i, ch) for i, ch in enumerate(overview) if not _LOOSE.fullmatch(ch)]
    flat = "".join(ch for _, ch in kept)
    # The longest start of the phrase that is really in the overview: a quote whose verb ending
    # changed ("떠나" -> "떠난다", R3 live GPT-6 Luna) still counts when nearly all of it is real.
    low, high = 0, len(key)
    while low < high:  # a found prefix means every shorter one is found too
        mid = (low + high + 1) // 2
        low, high = (mid, high) if key[:mid] in flat else (low, mid - 1)
    if low < len(key) and (low < MIN_PREFIX_CHARS or low < PREFIX_SHARE * len(key)):
        return None
    start = flat.find(key[:low])
    end = kept[start + low - 1][0] + 1
    if low < len(key):  # a partial match ends mid-word: finish the overview's own word
        end += len(_WORD_REST.match(overview, end).group(0))
    quote = overview[kept[start][0] : end]
    if _SUSPECT.search(quote):
        return None
    if len(quote) > QUOTE_CHARS:  # cut at a space: still the overview's own words
        cut = quote.rfind(" ", 0, QUOTE_CHARS)
        quote = quote[: cut if cut > 0 else QUOTE_CHARS].rstrip(" ,") + "…"
    return quote


def _object(word: str) -> str:
    """을/를 by the last syllable's final consonant."""
    last = word[-1]
    final = "가" <= last <= "힣" and (ord(last) - ord("가")) % 28
    return f"{word}{'을' if final else '를'}"


def reason_for(
    pick: Pick, movie: dict, wanted: list[int], liked: list[int], quote: str | None,
    moods: list[str],
) -> str:  # fmt: skip
    """Server template from verified data only (the model's own words are never shown): a
    grounded overview quote first, then genres. Moods are worded as a fit, never as a fact."""
    own = movie["genre_ids"]
    liked_names = genre_names([g for g in own if g in liked][:2])
    if quote:
        told = [MOODS[m] for m in moods if m not in UNVERIFIABLE]
        if told:
            text = f'줄거리의 "{quote}" 부분을 보면 {_object(", ".join(told))} 찾을 때 볼 만해.'
        else:
            text = f'줄거리의 "{quote}" 내용이 요청과 닿아 있어 골랐어.'
        if pick.reason_code == "preference_match" and liked_names:
            text += f" 좋아하는 {liked_names} 장르이기도 해."
        return text
    if pick.reason_code == "preference_match" and liked_names:
        return f"좋아하는 {liked_names} 장르와 잘 맞는 작품이야."
    if set(own) & set(wanted):
        return f"{genre_names([g for g in own if g in wanted][:2])} 장르 작품이야."
    names = genre_names(own[:2])
    return (
        f"{names} 장르 작품으로, 요청한 조건에 맞춰 골랐어."
        if names
        else "요청한 조건에 맞춰 골랐어."
    )


_TITLE = re.compile(r"「([^」\n]{1,200})」")


def previous_titles(history: list[dict]) -> set[str]:
    """Titles the server itself put in earlier answers (「…」). Used only to leave titles out
    ("not those"), never to add one: an earlier id or title is not verified for this request."""
    return {t for m in history if m["role"] == "assistant" for t in _TITLE.findall(m["content"])}


def is_strict(answer: Answer) -> bool:
    """A mood or subject request: every pick needs relevance and a grounded quote."""
    return bool(answer.moods) or answer.theme_request


def screen(ledger: Ledger, answer: Answer, history: list[dict]) -> tuple[list[tuple], Counter]:
    """The model's picks that may become cards, as (pick, movie, quote, moods), and why the
    others were dropped (counts only: "invalid", "cues", "grounding")."""
    wanted = answer.genre_ids
    # Excluded genres and each mood's genre veto; an asked genre is never vetoed (Answer also
    # drops a mood that contradicts it).
    vetoed = set(answer.excluded_genre_ids).union(
        *(MOOD_CONFLICTS.get(m, set()) for m in answer.moods)
    ) - set(wanted)
    strict = is_strict(answer)
    soft = bool(SOFT_MOODS & set(answer.moods))
    shown_before = previous_titles(history) if answer.exclude_previous else set()
    picks, seen, dropped = [], set(), Counter()
    for pick in answer.selected_movies[:20]:
        # Only the capped, recommendable stores: an invented id, one from an earlier turn, a
        # low-quality or past-the-cap title (also via details) is never a card.
        seen_before = pick.movie_id in seen
        item = None if seen_before else ledger.card_item(pick.movie_id, answer.include_watched)
        seen.add(pick.movie_id)
        movie = item["movie"] if item else None
        if (
            movie is None
            or (movie["watched"] and not answer.include_watched)
            or (wanted and not set(movie["genre_ids"]) & set(wanted))
            or set(movie["genre_ids"]) & vetoed
            or movie["title"] in shown_before
        ):
            dropped["invalid"] += 1
            continue
        if soft and conflict_cues(item["overview"]):
            dropped["cues"] += 1
            continue
        # A quote is shown only for mood/subject requests; for a plain genre request it would
        # not explain anything, so the genre template is used (R2 live).
        quote = grounded(pick.evidence, item["overview"]) if strict else None
        moods = [m for m in pick.matched_moods if m in answer.moods]
        if strict and (pick.relevance not in RELEVANT or not quote
                       or (answer.moods and not moods)):  # fmt: skip
            dropped["grounding"] += 1  # a fit the server cannot ground is not a recommendation
            continue
        picks.append((pick, movie, quote, moods))
    if strict:  # the model's "high" before "medium", its own order kept within each
        picks.sort(key=lambda p: RELEVANT.index(p[0].relevance))
    return picks[:MAX_SELECTED], dropped


def reselect_note(dropped: Counter) -> str:
    """One extra turn when every mood/subject pick was dropped: counts, never titles or text."""
    return (
        "[서버 안내] 고른 영화가 모두 제외됐다 "
        f"(줄거리에 범죄·전쟁·폭력·공포 단서 {dropped['cues']}편, "
        f"overview에 없는 evidence나 낮은 relevance {dropped['grounding']}편, "
        f"조건 밖 {dropped['invalid']}편). 이번 요청에서 조회한 후보 중 conflict_cues가 없고 "
        "요청 분위기에 맞는 영화를 다시 고르거나, 필요하면 관련 장르를 더 조회한 뒤 "
        "지정된 JSON 객체 하나만 출력하라. 맞는 영화가 없으면 selected_movies를 빈 배열로 둔다."
    )


EXPLORE = (
    "[서버 안내] 고른 영화가 없다. 관련된 다른 장르나 다음 page를 한 번 더 조회해 보고, "
    "요청에 맞는 영화만 골라 지정된 JSON 객체 하나만 출력하라. "
    "그래도 맞는 영화가 없으면 selected_movies를 빈 배열로 둔다."
)
NO_OFFER = (
    "[서버 안내] 고른 영화 중 사용자의 OTT 조건에 맞게 국내 구독형으로 볼 수 있는 작품이 없었다. "
    "이번 요청에서 조회한 다른 후보를 고르거나, 필요하면 discover_movies의 provider_codes로 조회한 "
    "뒤 요청에 맞는 영화만 골라 지정된 JSON 객체 하나만 출력하라."
)


def reselect(
    chat: Chat, ledger: Ledger, messages: list, system: list, answer: Answer, final: str | None,
    note: str,
) -> Answer:  # fmt: skip
    """At most one reselect turn per request, inside the model-call budget. Only the picks are
    taken from the new answer: the conditions the user's request set (moods, genres, OTT ...)
    stay the first answer's (R3). Returns the same answer object when nothing changed."""
    if chat.reselects or chat.model_calls >= settings.kino_max_model_calls:
        return answer
    chat.reselects += 1
    messages += [{"role": "assistant", "content": [{"text": final or "-"}]},
                 {"role": "user", "content": [{"text": note}]}]  # fmt: skip
    again = tool_loop(chat, ledger, messages, system)
    retry = parse_answer(again) if again is not None else None
    if retry and retry.intent == "recommend":
        return answer.model_copy(update={"selected_movies": retry.selected_movies})
    return answer


def recommend(
    chat: Chat, ledger: Ledger, ctx: dict, answer: Answer, history: list[dict]
) -> Outcome:
    subscribed = set(ctx["preferences"]["provider_codes"])
    liked = ctx["preferences"]["genre_ids"]
    wanted = answer.genre_ids
    strict = is_strict(answer)
    named = set(answer.provider_codes)  # settle(): only OTTs the user named
    latest = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    if _UNMAPPED_OTT.search(latest) and not named:
        return Outcome(TEXT["unverified_provider"], None)  # never shown as another OTT's title
    picks, dropped = screen(ledger, answer, history)
    chat.discarded += sum(dropped.values())

    items, unverified, checked = [], 0, 0
    elsewhere = []  # person-search titles skipped only for lacking a KR subscription OTT
    limits = {"my_ott": 0 if answer.only_other_ott else MY_OTT,
              "other_ott": 0 if answer.only_my_ott else OTHER_OTT}  # fmt: skip
    if not subscribed:
        limits = {"general": GENERAL}
    for pick, movie, quote, moods in picks:
        if all(sum(i["category"] == c for i in items) >= n for c, n in limits.items()):
            break
        body = providers_of(chat, ledger, movie["id"])
        checked += 1
        # Only catalog-mapped KR providers (code set): unmapped ones are unverified.
        offers = [p for p in body["providers"] if p["code"]]
        flatrate = [p for p in offers if "flatrate" in p["types"]
                    and (not named or p["code"] in named)]  # fmt: skip
        if not subscribed and not named:
            category, suffix = "general", ""
        elif body["providers_status"] == "unavailable":
            unverified += 1  # unknown is not "none": never put into an OTT group
            continue
        elif not flatrate:
            if not named and movie["id"] in ledger.person_ids and len(elsewhere) < ELSEWHERE:
                elsewhere.append((pick, movie, quote, moods, offers))
            continue  # rent/buy only, not in Korea, or not on the OTT the user named
        elif not subscribed:
            category, suffix = "general", f" {flatrate[0]['name']}에서 구독으로 볼 수 있어."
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
            "reason": reason_for(pick, movie, wanted, liked, quote, moods) + suffix,
            "category": category,
        })  # fmt: skip

    partial = PARTIAL if ledger.failed else ""
    if not items and elsewhere:
        # Asked for a person's films: say where they are instead of "nothing found".
        for pick, movie, quote, moods, offers in elsewhere:
            paid = [p for p in offers if {"rent", "buy"} & set(p["types"])]
            suffix = (f" 국내 OTT 구독으로는 볼 수 없고, {paid[0]['name']}에서 대여·구매할 수 있어."
                      if paid else " 국내 OTT에서는 아직 볼 수 없는 작품이야.")  # fmt: skip
            items.append({
                "movie": movie,
                "providers": offers,
                "reason": reason_for(pick, movie, wanted, liked, quote, moods) + suffix,
                "category": "elsewhere",
            })  # fmt: skip
        titles = ", ".join(f"「{i['movie']['title']}」" for i in items)
        text = (f"찾은 작품 {len(items)}편은 국내 OTT에서 구독으로 볼 수 없어. "
                "볼 수 있는 방법을 함께 적었어.")  # fmt: skip
        return Outcome(f"{text}{partial}\n추천한 영화: {titles}", items)
    if not items:
        if unverified and unverified == checked:
            raise ChatFailure(*WEB_DOWN)  # no OTT could be checked: unknown, not "none"
        if named:
            text = TEXT["none_provider"]
        elif subscribed and answer.only_my_ott:
            text = TEXT["none_my_ott"]
        elif subscribed and limits["my_ott"] == 0:
            text = TEXT["none_other_ott"]
        else:
            text = TEXT["none_mood"] if strict and not picks else TEXT["none"]
        if unverified:
            text += " 일부 작품은 OTT 정보를 확인하지 못해 제외했어."
        # checked, none unknown: the picks fit the mood but not the OTT condition
        no_offer = strict and checked > 0 and not unverified
        return Outcome(text + partial, None, no_offer)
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
    if answer.moods:
        text += MOOD_NOTE
    # Card titles in the text let a follow-up ("방금 추천한 것 말고") name them.
    titles = ", ".join(f"「{i['movie']['title']}」" for i in items)
    return Outcome(f"{text}{partial}\n추천한 영화: {titles}", items)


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
        elif (answer and answer.intent == "greeting" and not (ledger.found or ledger.failed)
              and _WANTS_MOVIES.search(history[-1]["content"])):  # fmt: skip
            note = NOT_A_GREETING  # a recommendation request read as a greeting, no lookup
        elif (answer and answer.intent == "movie_info" and ledger.person_ids
              and _PERSON_FILMS.search(history[-1]["content"])):  # fmt: skip
            note = PERSON_LIST  # a person's films read as one same-named title
        if note and chat.model_calls < settings.kino_max_model_calls:
            chat.repairs += 1  # one repair turn, inside the same budget
            messages += [{"role": "assistant", "content": [{"text": final or "-"}]},
                         {"role": "user", "content": [{"text": note}]}]  # fmt: skip
            final = tool_loop(chat, ledger, messages, system)
            answer = parse_answer(final) if final is not None else None
        if answer and answer.intent == "recommend":
            answer = settle(answer, history)
        note = None
        if answer and answer.intent == "recommend" and is_strict(answer):
            if not answer.selected_movies:
                note = EXPLORE  # chose nothing from what it saw (R3 live: GPT-6 Luna)
            elif not (screened := screen(ledger, answer, history))[0]:
                note = reselect_note(screened[1])
        if note:
            answer = reselect(chat, ledger, messages, system, answer, final, note)
        candidates = len(ledger.candidates) + len(ledger.watched)
        lookup_intent = answer is None or answer.intent in LOOKUP_INTENTS
        if ledger.failed and not ledger.found and lookup_intent:
            raise ChatFailure(*WEB_DOWN)  # nothing verified because of an outage
        if answer is None:
            outcome_code = "unparsed" if final is not None else "budget"
            outcome = Outcome(TEXT["unclear"], None)
        elif answer.intent == "recommend":
            outcome = recommend(chat, ledger, ctx, answer, history)
            if outcome.no_offer:  # every pick failed the OTT check (R3 live: GPT-6 Luna)
                before = answer
                answer = reselect(chat, ledger, messages, system, answer, final, NO_OFFER)
                if answer is not before:
                    outcome = recommend(chat, ledger, ctx, answer, history)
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
            "cached_tokens=%d reasoning_tokens=%d discarded=%d cards=%d repairs=%d reselects=%d "
            "seconds=%.2f",
            chat.request_id, llm.model_label("chat"), PROMPT_VERSION, outcome_code,
            chat.model_calls, chat.tool_calls, chat.verify_calls, ledger.failed,
            chat.input_tokens, chat.output_tokens, candidates, chat.cached_tokens,
            chat.reasoning_tokens, chat.discarded, cards,
            chat.repairs, chat.reselects, time.monotonic() - started,
        )  # fmt: skip
