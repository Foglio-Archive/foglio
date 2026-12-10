"""Taste analysis (FGL-10; Notion 03 §7, 06 §8): POST /api/ai/taste.

The statistics, the revision and the watched list come from Web (/internal/report/context,
the same taste_context() as GET /api/me/report); nothing is recomputed here. The revision is
compared before any work and again right before answering, so an analysis is never paired
with numbers that changed meanwhile. The model only writes the summary and picks among
candidates this request fetched; numbers it writes must be input numbers, otherwise the
server's own sentences are used. Recommendations are Web MovieSummary DTOs with server
reasons: recommendable (R5), never watched (whole history, also for a yearly report)."""

import json
import logging
import re
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.clients import bedrock
from app.clients.web import WebError
from app.core.config import settings
from app.core.errors import ApiError
from app.services.orchestrator import Chat, web_failure
from app.services.tools import GENRES

log = logging.getLogger("app.taste")
PROMPT_VERSION = "taste-v1"
SYSTEM_PROMPT = (Path(__file__).parent.parent / "prompts" / "taste_system.txt").read_text("utf-8")
MAX_RECOMMENDATIONS = 3
MAX_CANDIDATES = 20
SMALL_SAMPLE = 4  # 1~4 watched: the summary says the sample is small
MIN_CALL_SECONDS = 3.0
SMALL_NOTE = "아직 기록이 적어서 취향을 단정하기는 어려워요."
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_JSON = re.compile(r"\{.*\}", re.S)
# Runtime is not watch time; no personality claims; people are the server's sentence (a model
# once misspelled a director); formal "~니다" breaks the report's 해요체.
_BANNED = ("시간", "성격", "MBTI", "감독", "배우", "니다")
_SENTENCE_END = re.compile(r"[.!?](?:\s|$)")

REPORT_CHANGED = (409, "REPORT_CHANGED", "리포트가 바뀌었어요. 다시 분석해 주세요.")
NO_HISTORY = (409, "NO_WATCH_HISTORY", "관람 기록이 있어야 분석할 수 있어요.")
WEB_DOWN = (
    503,
    "UPSTREAM_UNAVAILABLE",
    "영화 정보를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.",
)
AI_DOWN = (503, "AI_UNAVAILABLE", "잠시 후 다시 시도해 주세요.")
TIMEOUT = (503, "AI_UNAVAILABLE", "분석 시간이 초과됐어요. 잠시 후 다시 시도해 주세요.")
BAD_OUTPUT = (502, "UPSTREAM_ERROR", "분석 결과를 만들지 못했어요. 잠시 후 다시 시도해 주세요.")
_STATUS = {"AUTH_REQUIRED": 401, "ONBOARDING_REQUIRED": 409, "UPSTREAM_UNAVAILABLE": 503}


class Pick(BaseModel):
    model_config = ConfigDict(extra="ignore")
    movie_id: int
    reason_code: str = "theme_match"


class ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    summary: str = Field(default="", max_length=1000)
    recommendations: list[Pick] = []


def context(job: Chat, year: int | None) -> dict:
    job.check()
    try:
        return job.web.context(job.session, job.request_id, job.deadline, year)
    except WebError as exc:
        failure = web_failure(exc)
        raise ApiError(_STATUS.get(failure.code, 503), failure.code, failure.message) from None


def collect(job: Chat, ctx: dict) -> tuple[list[dict], int, int]:
    """Unwatched recommendable titles of the report's top genres (else preferred genres):
    (candidates, lookups, failed lookups). A Web 401/409 ends the request."""
    report, prefs = ctx["report"], ctx["preferences"]
    genres = [g["id"] for g in report["genres"]][:3] or prefs["genre_ids"][:3]
    watched = set(ctx["watched_movie_ids"])  # whole history, whatever the report year
    found: dict[int, dict] = {}
    failed = 0
    queries = [{"action": "discover", "genre_ids": genres, "sort": sort, "page": 1}
               for sort in ("popular", "rating")]  # fmt: skip
    for body in queries:
        job.check()
        job.tool_calls += 1
        try:
            page = job.web.query(job.session, job.request_id, job.deadline, body)
        except WebError as exc:
            if exc.status in (401, 409):
                failure = web_failure(exc)
                raise ApiError(_STATUS[failure.code], failure.code, failure.message) from None
            failed += 1
            continue
        for item in page["items"]:
            movie = item["movie"]
            if item["recommendable"] and not movie["watched"] and movie["id"] not in watched:
                found.setdefault(movie["id"], item)
    return list(found.values())[:MAX_CANDIDATES], len(queries), failed


def model_input(ctx: dict, year: int | None, candidates: list[dict]) -> dict:
    report, names = ctx["report"], {g["id"]: g["name"] for g in ctx["report"]["genres"]}
    return {
        "period": f"{year}년" if year else "전체 기간",
        "watched_count": report["watched_count"],
        "small_sample": report["watched_count"] <= SMALL_SAMPLE,
        "runtime_minutes": report["runtime_minutes"],
        "runtime_known_count": report["runtime_known_count"],
        "genre_occurrences": report["genre_occurrences"],
        "genres": [{k: g[k] for k in ("name", "count", "percentage")} for g in report["genres"]],
        "monthly": [m for m in report["monthly"] if m["count"]],
        "top_artists": [{k: a[k] for k in ("name", "roles", "watched_count")}
                        for a in report["top_artists"]],  # fmt: skip
        "preferred_genres": [names[g] for g in ctx["preferences"]["genre_ids"] if g in names],
        "candidates": [{
            "movie_id": c["movie"]["id"], "title": c["movie"]["title"],
            "year": c["movie"]["release_year"],
            "genres": [names[g] for g in c["movie"]["genre_ids"] if g in names],
            "overview": (c["overview"] or "")[:120],
        } for c in candidates],
    }  # fmt: skip


def verified_interpretation(text: str, ctx: dict) -> str | None:
    """The model's interpretive sentences when they make no factual claim the server cannot
    check: no digits (every number is written by the server), no genre the user's report
    or preferences do not have, no watch-time or personality wording. Else None."""
    text = " ".join(text.split())
    if not 5 <= len(text) <= 200 or _NUMBER.search(text) or any(b in text for b in _BANNED):
        return None
    if len(_SENTENCE_END.findall(text)) > 2:
        return None
    if not text.endswith((".", "!", "?")):
        text += "."  # the model sometimes drops the final period
    known = {g["name"] for g in ctx["report"]["genres"]}
    known |= {GENRES[g] for g in ctx["preferences"]["genre_ids"] if g in GENRES}
    if any(name in text for name in set(GENRES.values()) - known):
        return None
    return text


def template_summary(ctx: dict, year: int | None) -> str:
    report = ctx["report"]
    period = f"{year}년에" if year else "지금까지"
    top = report["genres"][:2]
    if top:
        listed = ", ".join(f"{g['name']}({g['count']}회)" for g in top)
        lines = [
            f"{period} {report['watched_count']}편을 기록했고, 가장 많이 본 장르는 {listed}예요."
        ]
    else:
        lines = [f"{period} {report['watched_count']}편의 관람 기록이 있어요."]
    if report["top_artists"]:
        a = report["top_artists"][0]
        lines.append(f"가장 자주 만난 영화인은 {a['name']}({a['watched_count']}편)이에요.")
    if report["watched_count"] <= SMALL_SAMPLE:
        lines.append(SMALL_NOTE)
    return " ".join(lines)


def reason(movie: dict, ctx: dict) -> str:
    names = {g["id"]: g["name"] for g in ctx["report"]["genres"]}
    top = [g["id"] for g in ctx["report"]["genres"][:3]]
    own = movie["genre_ids"]
    if hit := [g for g in own if g in top and g in names]:
        return f"많이 본 {names[hit[0]]} 장르와 이어지는 작품이에요."
    preferred = set(ctx["preferences"]["genre_ids"])
    if hit := [g for g in own if g in preferred and g in names]:
        return f"선호 장르인 {names[hit[0]]} 작품이에요."
    return "아직 보지 않은 작품 중 취향에 가까운 작품이에요."


def analyze(job: Chat, year: int | None, revision: str) -> dict:
    """Runs in the AI executor (blocking Web and Bedrock calls). Raises ApiError."""
    started, outcome, source, picked, candidates = time.monotonic(), "ok", "-", 0, []
    try:
        ctx = context(job, year)
        if ctx["revision"] != revision:
            raise ApiError(*REPORT_CHANGED)
        if ctx["report"]["watched_count"] == 0:
            raise ApiError(*NO_HISTORY)
        candidates, lookups, failed = collect(job, ctx)
        if not candidates and failed == lookups:
            raise ApiError(*WEB_DOWN)  # nothing could be checked: an outage, not "no titles"
        job.check(MIN_CALL_SECONDS)
        payload = json.dumps(model_input(ctx, year, candidates), ensure_ascii=False)
        try:
            response = bedrock.converse(
                [{"role": "user", "content": [{"text": payload}]}],
                [{"text": SYSTEM_PROMPT}],
                temperature=settings.taste_temperature,
                max_tokens=settings.taste_max_tokens,
            )
        except bedrock.BedrockError as exc:
            log.warning("bedrock error request_id=%s code=%s", job.request_id, exc)
            raise ApiError(*AI_DOWN) from None
        job.model_calls += 1
        usage = response.get("usage") or {}
        job.input_tokens += int(usage.get("inputTokens") or 0)
        job.output_tokens += int(usage.get("outputTokens") or 0)
        blocks = ((response.get("output") or {}).get("message") or {}).get("content") or []
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
        match = _JSON.search(text)
        try:
            answer = ModelAnswer.model_validate(json.loads(match.group(0))) if match else None
        except (ValueError, ValidationError):
            answer = None
        if answer is None:
            raise ApiError(*BAD_OUTPUT)

        # Facts and numbers: server sentences from the report. The model adds only an
        # interpretation that makes no claim the server cannot check.
        interpretation = verified_interpretation(answer.summary, ctx)
        source = "model" if interpretation else "template"
        summary = " ".join(filter(None, [template_summary(ctx, year), interpretation]))
        by_id = {c["movie"]["id"]: c["movie"] for c in candidates}
        chosen = []
        for pick in answer.recommendations:
            movie = by_id.get(pick.movie_id)  # only titles this request fetched and checked
            if movie is None or movie["id"] in {m["id"] for m in chosen}:
                job.discarded += 1
                continue
            chosen.append(movie)
        chosen = chosen[:MAX_RECOMMENDATIONS]
        picked = len(chosen)
        recommendations = [{**m, "reason": reason(m, ctx)} for m in chosen]

        if context(job, year)["revision"] != revision:
            raise ApiError(*REPORT_CHANGED)  # the records changed during the analysis
        job.check()  # past the deadline: the route has already answered with a timeout
        return {"report_revision": revision, "summary": summary,
                "recommendations": recommendations}  # fmt: skip
    except ApiError as exc:
        outcome = "timeout" if exc.message == TIMEOUT[2] else exc.code
        raise
    except Exception as exc:  # orchestrator.ChatFailure (deadline) or Cancelled
        outcome = getattr(exc, "code", type(exc).__name__)
        raise
    finally:
        log.info(
            "taste request_id=%s model=%s prompt=%s outcome=%s model_calls=%d web_queries=%d "
            "input_tokens=%d output_tokens=%d candidates=%d discarded=%d recommendations=%d "
            "summary=%s seconds=%.2f",
            job.request_id, settings.bedrock_model_id, PROMPT_VERSION, outcome, job.model_calls,
            job.tool_calls, job.input_tokens, job.output_tokens, len(candidates), job.discarded,
            picked, source, time.monotonic() - started,
        )  # fmt: skip
