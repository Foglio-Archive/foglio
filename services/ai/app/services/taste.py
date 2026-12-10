"""Taste analysis (FGL-10; Notion 03 §7, 06 §8): POST /api/ai/taste.

The statistics, the revision and the watched list come from Web (/internal/report/context,
the same taste_context() as GET /api/me/report); nothing is recomputed here. The revision is
compared before any work and again right before answering, so an analysis is never paired
with numbers that changed meanwhile. Every sentence is the server's: facts and numbers from
the report, and at most one interpretation that the statistics support. The server computes
which interpretations hold (R1); the model only picks one of them by code and genre ids, and
picks among the candidates this request fetched. Recommendations are Web MovieSummary DTOs
with server reasons: recommendable (R5), never watched (whole history, also for a yearly
report)."""

import json
import logging
import math
import re
import time
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.clients import llm
from app.clients.web import WebError
from app.core.config import settings
from app.core.errors import ApiError
from app.services.orchestrator import Chat, web_failure
from app.services.tools import GENRES

log = logging.getLogger("app.taste")
PROMPT_VERSION = "taste-v2"
SYSTEM_PROMPT = (Path(__file__).parent.parent / "prompts" / "taste_system.txt").read_text("utf-8")
MAX_RECOMMENDATIONS = 3
MAX_CANDIDATES = 20
SMALL_SAMPLE = 4  # 1~4 watched: the summary says the sample is small
MIN_CALL_SECONDS = 3.0
SMALL_NOTE = "아직 기록이 적어서 취향을 단정하기는 어려워요."
_JSON = re.compile(r"\{.*\}", re.S)

# Interpretation thresholds (no Notion value; conservative, FGL-10-B-R1 evidence). A genre's
# report "count" is the number of watched films with that genre (a film counts once per
# genre), so count / watched_count is the share of films; "percentage" in the report is per
# genre occurrence and is not used here.
CONCENTRATION_SHARE = 0.5  # the single top genre is in at least half of the watched films
CONCENTRATION_MIN = 3  # ... and in at least 3 of them
DIVERSITY_GENRES = 5  # at least 5 different genres watched
DIVERSITY_MAX_SHARE = 0.4  # ... and no genre in more than 40% of the films
FREQUENT_RANK = 3  # "often watched": a genre with at least the 3rd highest count
FREQUENT_MIN = 2  # ... and in at least 2 films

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


Code = Literal[
    "none", "genre_concentration", "genre_diversity", "preference_overlap",
    "preference_difference",
]  # fmt: skip


class Interpretation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    genre_ids: Annotated[list[int], Field(max_length=2)] = []


class ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    # Validated on its own: an unusable interpretation drops only the interpretation.
    interpretation: object = None
    # Read item by item: the model sometimes writes bare ids ("123") instead of objects, and
    # one bad item must not drop the whole analysis.
    recommendations: list = []

    def picks(self) -> list[int]:
        out = []
        for item in self.recommendations:
            try:
                raw = item if isinstance(item, dict) else {"movie_id": item}
                out.append(Pick.model_validate(raw).movie_id)
            except ValidationError:
                continue
        return out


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
        "preferred_genres": [genre_name(ctx, g) for g in ctx["preferences"]["genre_ids"]],
        # The only interpretations the statistics support; the model picks one (or none).
        "interpretations": [{"code": code, "genre_ids": list(ids)}
                            for code, options in interpretations(ctx).items()
                            for ids in sorted(options)] + [{"code": "none", "genre_ids": []}],
        "candidates": [{
            "movie_id": c["movie"]["id"], "title": c["movie"]["title"],
            "year": c["movie"]["release_year"],
            "genres": [names[g] for g in c["movie"]["genre_ids"] if g in names],
            "overview": (c["overview"] or "")[:120],
        } for c in candidates],
    }  # fmt: skip


def genre_name(ctx: dict, genre_id: int) -> str | None:
    names = {g["id"]: g["name"] for g in ctx["report"]["genres"]}
    return names.get(genre_id) or GENRES.get(genre_id)


def interpretations(ctx: dict) -> dict[str, set[tuple[int, ...]]]:
    """Which interpretations the report supports, with the genre ids each may name. Nothing
    for 1~4 watched films (the small-sample note is all that is said)."""
    report, prefs = ctx["report"], ctx["preferences"]["genre_ids"]
    watched = report["watched_count"]
    counts = {g["id"]: g["count"] for g in report["genres"]}
    if watched <= SMALL_SAMPLE or not counts:
        return {}
    ranked = sorted(counts.values(), reverse=True)
    top = ranked[0]
    leaders = [g for g, n in counts.items() if n == top]
    third = ranked[min(FREQUENT_RANK, len(ranked)) - 1]
    frequent = {g for g, n in counts.items() if n >= third and n >= FREQUENT_MIN}
    out: dict[str, set[tuple[int, ...]]] = {}
    if len(leaders) == 1 and top >= max(
        CONCENTRATION_MIN, math.ceil(watched * CONCENTRATION_SHARE)
    ):
        out["genre_concentration"] = {(leaders[0],)}
    if len(counts) >= DIVERSITY_GENRES and top <= watched * DIVERSITY_MAX_SHARE:
        out["genre_diversity"] = {()}
    if overlap := {(g,) for g in prefs if g in frequent}:
        out["preference_overlap"] = overlap
    elif prefs and len(leaders) == 1 and leaders[0] not in prefs:
        # Set as preferred, yet the single top genre is another one: "watched more of Y".
        out["preference_difference"] = {(g,) for g in prefs if genre_name(ctx, g)}
    return out


def interpretation_text(answer: ModelAnswer, ctx: dict) -> tuple[str, str | None]:
    """(code, sentence) for the model's pick when the report supports it, else ("none", None).
    The model's own words are never used."""
    try:
        picked = Interpretation.model_validate(answer.interpretation or {"code": "none"})
    except ValidationError:
        return "invalid", None
    allowed = interpretations(ctx)
    key = tuple(picked.genre_ids)
    if picked.code == "none" or key not in allowed.get(picked.code, set()):
        return ("none" if picked.code == "none" else "rejected"), None
    if picked.code == "genre_concentration":
        return picked.code, f"특히 {genre_name(ctx, key[0])} 장르 작품을 자주 보는 편이에요."
    if picked.code == "genre_diversity":
        return picked.code, "한 장르에 치우치지 않고 여러 장르를 고르게 보는 편이에요."
    if picked.code == "preference_overlap":
        name = genre_name(ctx, key[0])
        return picked.code, f"설정한 선호 장르인 {name} 작품을 실제로도 자주 보는 편이에요."
    top = max(ctx["report"]["genres"], key=lambda g: g["count"])
    return picked.code, (
        f"설정한 선호 장르는 {genre_name(ctx, key[0])}이지만, "
        f"실제 기록에서는 {top['name']} 장르를 더 많이 봤어요."
    )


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
        most = report["top_artists"][0]["watched_count"]
        tied = [a["name"] for a in report["top_artists"] if a["watched_count"] == most]
        if len(tied) == 1:
            lines.append(f"가장 자주 만난 영화인은 {tied[0]}({most}편)이에요.")
        else:  # a tie: no single "most" person
            lines.append(f"가장 자주 만난 영화인은 {', '.join(tied)}(각 {most}편)이에요.")
    if report["watched_count"] <= SMALL_SAMPLE:
        lines.append(SMALL_NOTE)
    return " ".join(lines)


def reason(movie: dict, ctx: dict) -> str:
    names = {g["id"]: g["name"] for g in ctx["report"]["genres"]}
    top = [g["id"] for g in ctx["report"]["genres"][:3]]
    own = movie["genre_ids"]
    if hit := [g for g in own if g in top and g in names]:
        return f"많이 본 {'·'.join(names[g] for g in hit[:2])} 장르와 이어지는 작품이에요."
    preferred = set(ctx["preferences"]["genre_ids"])
    if hit := [g for g in own if g in preferred and g in names]:
        return f"선호 장르인 {names[hit[0]]} 작품이에요."
    return "아직 보지 않은 작품 중 취향에 가까운 작품이에요."


def reasons(movies: list[dict], ctx: dict) -> list[str]:
    """One reason per movie. A sentence that repeats an earlier one gets the movie's own release
    year (FGL-09-B-R3: three identical reasons); without one it stays as it is, never padded."""
    out: list[str] = []
    for movie in movies:
        text = reason(movie, ctx)
        if text in out and movie.get("release_year"):
            text = text.replace("작품이에요.", f"{movie['release_year']}년 작품이에요.")
        out.append(text)
    return out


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
            response = llm.converse(
                [{"role": "user", "content": [{"text": payload}]}],
                [{"text": SYSTEM_PROMPT}],
                feature="taste",
                deadline=job.deadline,
                temperature=settings.taste_temperature,
                max_tokens=settings.taste_max_tokens,
            )
        except llm.ModelError as exc:
            log.warning("model error request_id=%s code=%s", job.request_id, exc)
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

        # Facts and numbers: server sentences from the report; then at most one
        # interpretation the report supports, also a server sentence.
        source, interpretation = interpretation_text(answer, ctx)
        summary = " ".join(filter(None, [template_summary(ctx, year), interpretation]))
        by_id = {c["movie"]["id"]: c["movie"] for c in candidates}
        chosen = []
        for movie_id in answer.picks():
            movie = by_id.get(movie_id)  # only titles this request fetched and checked
            if movie is None or movie["id"] in {m["id"] for m in chosen}:
                job.discarded += 1
                continue
            chosen.append(movie)
        chosen = chosen[:MAX_RECOMMENDATIONS]
        picked = len(chosen)
        recommendations = [
            {**m, "reason": r} for m, r in zip(chosen, reasons(chosen, ctx), strict=True)
        ]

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
            "interpretation=%s seconds=%.2f",
            job.request_id, llm.model_label("taste"), PROMPT_VERSION, outcome, job.model_calls,
            job.tool_calls, job.input_tokens, job.output_tokens, len(candidates), job.discarded,
            picked, source, time.monotonic() - started,
        )  # fmt: skip
