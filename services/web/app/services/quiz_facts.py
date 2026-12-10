"""Verified quiz facts for Game (FGL-10; Notion 03 §11.1, 06 §9). No user data is read.

Every fact has exactly one correct candidate, checked here against TMDB data this request
fetched (details + credits, the same 30 min cache as the movie detail API):

- director: the film's only credited Director; wrong answers direct none of it.
- actor: one of its first billed cast; wrong answers are in none of its cast (id and name).
- release_year: the year of TMDB `release_date` (never the Korean release date).
- genre: one of its genres; the other options are in none of its genres.
- title: a clue "<director> 감독이 연출한 <year>년 개봉 영화"; the other three titles were
  not directed by that person, so only one option fits the clue.

Candidate texts never appear in the movie title or the clue: Game puts both into its fixed
question template and rejects options that leak into the question."""

import random
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from app.clients.tmdb import LANGUAGE, REGION, TmdbError
from app.core import clock
from app.core.errors import ApiError
from app.services import movies
from app.services.quality import RECOMMENDATION_MIN_VOTES, recommendable

CATEGORIES = ("director", "actor", "release_year", "genre", "title")
POOL_PAGES = 5  # discover pages a request may draw from (popularity order)
DETAIL_LIMIT = 14  # films whose details + credits one request may look up
PER_CATEGORY = 2  # facts per category, so the generator can choose and Game can verify
TOP_CAST = 3  # the correct actor is one of the first three billed
DISCOVER = {
    "language": LANGUAGE,
    "region": REGION,
    "include_adult": "false",
    "sort_by": "popularity.desc",
    "vote_count.gte": RECOMMENDATION_MIN_VOTES,  # asked of TMDB too, as the home genres row
}


def norm(value: str) -> str:
    return " ".join(value.split()).casefold()


# Options are shown to Korean players and must be copied verbatim by the generator: Hangul,
# Latin (with accents), digits, spaces and plain punctuation only. A name or title in another
# script, or with symbols (curly quotes, "*"), is never used as an option.
_READABLE = re.compile(r"^[가-힣A-Za-zÀ-ÖØ-öø-ÿ0-9 .,'·:!?&()\-]{1,60}$")


def spaced(value: str | None) -> str | None:
    """NFC and single spaces (TMDB text may hold no-break spaces)."""
    return " ".join(unicodedata.normalize("NFC", value).split()) if value else None


def readable(value: str) -> bool:
    return bool(_READABLE.match(value))


def clean(value: str | None) -> str | None:
    """spaced() text when it can be an option, else None."""
    text = spaced(value)
    return text if text and readable(text) else None


@dataclass
class Film:
    id: int
    title: str
    release_date: str
    year: int
    genre_ids: list[int]
    # Everyone credited, readable or not: a director or actor whose name cannot be an
    # option still makes a film co-directed, or a name already in its cast.
    directors: list[tuple[int, str]]
    top_cast: list[tuple[int, str]]  # billing order, first 10
    cast_ids: set[int]  # every credited cast member
    cast_names: set[str]  # normalized


def person(raw: dict) -> tuple[int, str] | None:
    try:
        pid = movies.positive_int(raw.get("id"))
    except TmdbError:
        return None
    name = spaced(movies.text(raw.get("name")) or movies.text(raw.get("original_name")))
    return (pid, name) if name else None


def film_of(data: dict, genre_names: dict[int, str]) -> Film | None:
    """A film usable for facts, or None when a needed fact is missing or ambiguous."""
    base = movies.parse_movie(data)
    title = clean(base["title"])
    if not title or not base["release_date"]:
        return None
    directors, cast = movies.people_of(data["credits"])
    all_cast = [p for p in (person(c) for c in movies.results(data["credits"], "cast")) if p]
    genre_ids = [g for g in base["genre_ids"] if g in genre_names]
    film = Film(
        id=base["id"],
        title=title,
        release_date=base["release_date"],
        year=int(base["release_date"][:4]),
        genre_ids=list(dict.fromkeys(genre_ids)),
        directors=[p for p in (person(d) for d in directors) if p],
        top_cast=[p for p in (person(c) for c in cast) if p],
        cast_ids={pid for pid, _ in all_cast},
        cast_names={norm(name) for _, name in all_cast},
    )
    if not (film.genre_ids and film.directors and film.top_cast):
        return None
    return film


def candidates(rng: random.Random, correct: str, wrong: list[str]) -> tuple[list[dict], str]:
    texts = [correct, *wrong]
    rng.shuffle(texts)
    out = [{"candidate_id": f"cand-{i:02d}", "text": t} for i, t in enumerate(texts, 1)]
    return out, next(c["candidate_id"] for c in out if c["text"] == correct)


def leaks(texts: list[str], *questions: str) -> bool:
    """An option inside the question text (Game's template uses the title or the clue)."""
    return any(norm(t) in norm(q) for t in texts for q in questions if q)


def pick_people(rng, pool: list[tuple[int, str]], banned_ids: set[int], banned_names: set[str]):
    seen, out = set(banned_names), []
    for pid, name in rng.sample(pool, len(pool)):
        key = norm(name)
        if pid in banned_ids or key in seen or not readable(name):
            continue
        seen.add(key)
        out.append(name)
        if len(out) == 3:
            return out
    return None


def director_fact(rng, film: Film, others: list[Film], _genres) -> dict | None:
    if len(film.directors) != 1:  # co-directed: "the director" would be ambiguous
        return None
    pid, name = film.directors[0]
    if not readable(name):
        return None
    pool = [d for o in others for d in o.directors]
    wrong = pick_people(rng, pool, {pid}, {norm(name)})
    if not wrong or leaks([name, *wrong], film.title):
        return None
    return {
        "correct": name,
        "wrong": wrong,
        "explanation": f"「{film.title}」의 감독은 {name}입니다.",
    }


def actor_fact(rng, film: Film, others: list[Film], _genres) -> dict | None:
    names = Counter(norm(n) for _, n in film.top_cast)
    lead = [p for p in film.top_cast[:TOP_CAST]
            if names[norm(p[1])] == 1 and readable(p[1])]  # no namesake  # fmt: skip
    if not lead:
        return None
    pid, name = rng.choice(lead)
    pool = [c for o in others for c in o.top_cast[:5]]
    wrong = pick_people(rng, pool, film.cast_ids, film.cast_names)
    if not wrong or leaks([name, *wrong], film.title):
        return None
    return {
        "correct": name,
        "wrong": wrong,
        "explanation": f"「{film.title}」의 출연 배우 중 한 명은 {name}입니다.",
    }


def release_year_fact(rng, film: Film, _others, _genres) -> dict | None:
    latest = int(clock.kst_today()[:4]) + 1
    near = [y for y in range(film.year - 4, film.year + 5) if y != film.year and y <= latest]
    if len(near) < 3:
        return None
    correct = f"{film.year}년"
    wrong = [f"{y}년" for y in rng.sample(near, 3)]
    if leaks([correct, *wrong], film.title):
        return None
    return {
        "correct": correct,
        "wrong": wrong,
        "explanation": f"「{film.title}」의 원본 개봉일은 {film.release_date}입니다.",
    }


def genre_fact(rng, film: Film, _others, genres: dict) -> dict | None:
    names, requested = genres["names"], genres["requested"]
    own = [g for g in film.genre_ids if g != requested] or film.genre_ids
    correct_id = rng.choice(own)
    outside = [g for g in names if g not in film.genre_ids]
    if len(outside) < 3:
        return None
    wrong = [names[g] for g in rng.sample(outside, 3)]
    correct = names[correct_id]
    if leaks([correct, *wrong], film.title):
        return None
    listed = ", ".join(names[g] for g in film.genre_ids)
    return {
        "correct": correct,
        "wrong": wrong,
        "explanation": f"「{film.title}」의 장르는 {listed}입니다.",
    }


def title_fact(rng, film: Film, others: list[Film], _genres) -> dict | None:
    if len(film.directors) != 1:
        return None
    pid, name = film.directors[0]
    if not readable(name):
        return None
    clue = f"{name} 감독이 연출한 {film.year}년 개봉 영화"
    seen, wrong = {norm(film.title)}, []
    for other in rng.sample(others, len(others)):
        # Unique answer: no other option was directed by the clue's director.
        if pid in {d for d, _ in other.directors} or norm(name) in {
            norm(n) for _, n in other.directors
        }:
            continue
        if norm(other.title) in seen:
            continue
        seen.add(norm(other.title))
        wrong.append(other.title)
        if len(wrong) == 3:
            break
    if len(wrong) < 3 or leaks([film.title, *wrong], clue):
        return None
    return {
        "correct": film.title,
        "wrong": wrong,
        "clue": clue,
        "explanation": f"{clue}는 「{film.title}」입니다.",
    }


BUILDERS = {
    "director": director_fact,
    "actor": actor_fact,
    "release_year": release_year_fact,
    "genre": genre_fact,
    "title": title_fact,
}


def pool_films(genre_id: int | None, rng: random.Random) -> list[dict]:
    """Recommendable (R5) discover titles from page 1 and one random later page."""
    params = {**DISCOVER, **({"with_genres": str(genre_id)} if genre_id else {})}
    first = movies.get_list("/discover/movie", params, 1)
    pages = min(movies.count(first, "total_pages"), POOL_PAGES)
    datas = [first]
    if pages > 1:
        datas.append(movies.get_list("/discover/movie", params, rng.randint(2, pages)))
    found = movies.unique_movies(
        movies.parse_movie(r) for data in datas for r in movies.results(data)
    )
    return [
        m
        for m in found
        if recommendable(m) and not m["adult"] and (genre_id is None or genre_id in m["genre_ids"])
    ]


def quiz_facts(
    genre_names: dict[int, str],
    genre_id: int | None,
    count: int,
    rng: random.Random | None = None,
) -> list[dict]:
    rng = rng or random.Random()
    listed = pool_films(genre_id, rng)
    chosen = rng.sample(listed, min(len(listed), DETAIL_LIMIT))
    looked = list(movies._pool.map(lambda m: movies._safe(movies.movie_base, m["id"]), chosen))
    failures = [r for r in looked if isinstance(r, TmdbError) and r.status != 404]
    films = [
        f
        for f in (film_of(r, genre_names) for r in looked if not isinstance(r, TmdbError))
        if f and (genre_id is None or genre_id in f.genre_ids)
    ]
    genres = {"names": genre_names, "requested": genre_id}
    facts, used, uses, clues = [], set(), Counter(), set()
    for _ in range(PER_CATEGORY):
        for category in CATEGORIES:
            # Prefer films not used yet, so one game does not keep asking about one film.
            for film in sorted(films, key=lambda f: uses[f.id]):
                if (film.id, category) in used:
                    continue
                others = [o for o in films if o.id != film.id]
                built = BUILDERS[category](rng, film, others, genres)
                clue = built.get("clue") if built else None
                if not built or (clue and clue in clues):
                    continue
                options, correct_id = candidates(rng, built["correct"], built["wrong"])
                texts = [norm(c["text"]) for c in options]
                if len(set(texts)) != 4 or not all(texts):
                    continue
                facts.append({
                    "fact_id": f"fact-{len(facts) + 1:03d}",
                    "movie_id": film.id,
                    "movie_title": film.title,
                    "genre_ids": film.genre_ids,
                    "category": category,
                    "title_clue": built.get("clue"),
                    "correct_candidate_id": correct_id,
                    "candidates": options,
                    "explanation": built["explanation"],
                })  # fmt: skip
                used.add((film.id, category))
                uses[film.id] += 1
                if clue:
                    clues.add(clue)
                break
    if len(facts) < count:
        if failures and len(failures) * 2 >= len(chosen):
            raise failures[0]  # mostly an outage, not a lack of data: 502/503
        raise ApiError(409, "QUIZ_FACTS_INSUFFICIENT", "퀴즈를 만들 영화 정보가 부족합니다.")
    return facts
