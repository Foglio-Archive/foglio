"""Verified quiz facts for Game (FGL-10; Notion 03 §11.1, 06 §9). No user data is read.

Every fact has exactly one correct candidate, checked here against TMDB data this request
fetched (details + credits, the same 30 min cache as the movie detail API):

- director: the film's only credited Director; wrong answers direct none of it.
- actor: one of its first billed cast; wrong answers are in none of its cast (id and name).
- release_year: the year of TMDB `release_date` (never the Korean release date).
- genre: one of its genres; the other options are in none of its genres.
- title: a clue "<director> 감독이 연출한 <year>년 개봉 영화"; the other three titles were
  not directed by that person, so only one option fits the clue.

Credits are read here, not with the movie detail's people_of(): every credited id counts
for "co-directed" and "already in the cast", also people without a (readable) name, and a
credit list that cannot be read makes the facts that depend on it unusable.

The question names the film by its title and original release year (release_year: title
and a verified credit). A title search (page 1, cached) finds other films with the same
title; a fact whose film cannot be told apart from them is not made. "Unique" holds within
the data fetched and checked here.

Candidate texts never appear in the movie title or a clue: Game puts them into its fixed
question template and rejects options that leak into the question."""

import random
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from app.clients.tmdb import LANGUAGE, REGION, TmdbError
from app.core import clock
from app.core.errors import ApiError
from app.services import movies
from app.services.quality import RECOMMENDATION_MIN_VOTES, recommendable

CATEGORIES = ("director", "actor", "release_year", "genre", "title")
POOL_PAGES = 5  # discover pages a request may draw from (popularity order)
DETAIL_LIMIT = 14  # films whose details + credits one request may look up
TWIN_DETAIL_LIMIT = 6  # extra details of same-title films (release_year clue check)
MAX_TWINS = 3  # more same-title films than this: the film is not asked by its clue
PER_CATEGORY = 2  # facts per category, so the generator can choose and Game can verify
TOP_CAST = 3  # the correct actor is one of the first three billed
MAX_CAST = 10
DISCOVER = {
    "language": LANGUAGE,
    "region": REGION,
    "include_adult": "false",
    "sort_by": "popularity.desc",
    "vote_count.gte": RECOMMENDATION_MIN_VOTES,  # asked of TMDB too, as the home genres row
}
# No region: with one, TMDB search dates are that country's release (듄 1984 came back as
# 2002), while the question names the film by its original release_date year.
SEARCH = {"language": LANGUAGE, "include_adult": "false"}


def norm(value: str) -> str:
    return " ".join(value.split()).casefold()


# Options are shown to Korean players and must be copied verbatim by the generator: Hangul,
# Latin (with accents), digits, spaces and plain punctuation only. A name or title in another
# script, or with symbols (curly quotes, "*"), is never used as an option.
_READABLE = re.compile(r"^[가-힣A-Za-zÀ-ÖØ-öø-ÿ0-9 .,'·:!?&()\-]{1,60}$")


def spaced(value: str | None) -> str | None:
    """NFC and single spaces (TMDB text may hold no-break spaces)."""
    return " ".join(unicodedata.normalize("NFC", value).split()) if value else None


def readable(value: str | None) -> bool:
    return bool(value and _READABLE.match(value))


def clean(value: str | None) -> str | None:
    """spaced() text when it can be an option, else None."""
    text = spaced(value)
    return text if text and readable(text) else None


@dataclass
class Person:
    id: int
    name: str | None  # display name (name, else original_name); None if TMDB has neither
    keys: set[str]  # normalized name and original_name, for "same person" checks


@dataclass
class Credits:
    """Every credited person. None means that list could not be read completely."""

    directors: dict[int, Person] | None
    cast: dict[int, Person] | None
    top_cast: list[Person] = field(default_factory=list)  # billing order, deduped, first 10

    def director_keys(self) -> set[str]:
        return {k for p in (self.directors or {}).values() for k in p.keys}

    def cast_keys(self) -> set[str]:
        return {k for p in (self.cast or {}).values() for k in p.keys}


@dataclass
class Film:
    id: int
    title: str
    release_date: str
    year: int
    genre_ids: list[int]
    credits: Credits


def person(raw: dict) -> Person | None:
    """None only for a row without a valid id (the credit list is then unreadable)."""
    pid = raw.get("id")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    names = [spaced(movies.text(raw.get(k))) for k in ("name", "original_name")]
    display = next((n for n in names if n), None)
    return Person(pid, display, {norm(n) for n in names if n})


def read_credits(credits: dict) -> Credits:
    crew, cast = credits.get("crew"), credits.get("cast")
    directors: dict[int, Person] | None = None
    if isinstance(crew, list) and all(isinstance(r, dict) for r in crew):
        directors = {}
        for row in crew:
            if row.get("job") != "Director":
                continue
            found = person(row)
            if found is None:
                directors = None  # a director without an id: cannot count directors
                break
            same = directors.setdefault(found.id, found)  # repeated credit, one person
            same.keys |= found.keys
            same.name = same.name or found.name
    people: dict[int, Person] | None = None
    top: list[Person] = []
    if isinstance(cast, list) and all(isinstance(r, dict) for r in cast):
        people, billed = {}, []
        for row in cast:
            found = person(row)
            if found is None:
                people = None  # a cast member without an id: "not in the cast" is unknown
                break
            same = people.setdefault(found.id, found)
            same.keys |= found.keys
            same.name = same.name or found.name
            if isinstance(row.get("order"), int) and not isinstance(row.get("order"), bool):
                billed.append((row["order"], found.id))
        if people is not None:
            seen: set[int] = set()
            for _, pid in sorted(billed):
                if pid not in seen:
                    seen.add(pid)
                    top.append(people[pid])
            top = top[:MAX_CAST]
    return Credits(directors, people, top)


def film_of(data: dict, genre_names: dict[int, str]) -> Film | None:
    """A film usable for facts: R5 is checked again on the detail itself (a list entry and
    the detail can come from caches of different ages), then title and date are needed."""
    base = movies.parse_movie(data)
    if base["adult"] or not recommendable(base):
        return None
    title = clean(base["title"])
    if not title or not base["release_date"]:
        return None
    genre_ids = [g for g in base["genre_ids"] if g in genre_names]
    if not genre_ids:
        return None
    return Film(
        id=base["id"],
        title=title,
        release_date=base["release_date"],
        year=int(base["release_date"][:4]),
        genre_ids=list(dict.fromkeys(genre_ids)),
        credits=read_credits(data["credits"]),
    )


def sole_director(film: Film) -> Person | None:
    """The only credited director, with a readable name; None if co-directed or unknown."""
    directors = film.credits.directors
    if directors is None or len(directors) != 1:
        return None
    (only,) = directors.values()
    return only if readable(only.name) else None


def lead_actors(film: Film) -> list[Person]:
    """First billed actors whose readable name no other cast member shares."""
    if film.credits.cast is None:
        return []
    owners = Counter(k for p in film.credits.cast.values() for k in p.keys)
    return [p for p in film.credits.top_cast[:TOP_CAST]
            if readable(p.name) and owners[norm(p.name)] == 1]  # fmt: skip


def candidates(rng: random.Random, correct: str, wrong: list[str]) -> tuple[list[dict], str]:
    texts = [correct, *wrong]
    rng.shuffle(texts)
    out = [{"candidate_id": f"cand-{i:02d}", "text": t} for i, t in enumerate(texts, 1)]
    return out, next(c["candidate_id"] for c in out if c["text"] == correct)


def leaks(texts: list[str], *questions: str | None) -> bool:
    """An option inside the question text (Game's template uses the title and the clues)."""
    return any(norm(t) in norm(q) for t in texts for q in questions if q)


def pick_people(rng, pool: list[Person], banned_ids: set[int], banned_keys: set[str]):
    seen, out = set(banned_keys), []
    for p in rng.sample(pool, len(pool)):
        if p.id in banned_ids or not readable(p.name) or norm(p.name) in seen or p.keys & seen:
            continue
        seen |= p.keys
        out.append(p.name)
        if len(out) == 3:
            return out
    return None


@dataclass
class Context:
    """What the builders may read: the other verified films, genre names, and identity
    checks (same-title films) shared by the request."""

    rng: random.Random
    films: list[Film]
    names: dict[int, str]
    requested: int | None
    twins: dict[int, list[dict] | None]  # film id -> other same-title films (None: unknown)
    twin_credits: dict[int, Credits | None] = field(default_factory=dict)
    twin_budget: int = TWIN_DETAIL_LIMIT

    def others(self, film: Film) -> list[Film]:
        return [o for o in self.films if o.id != film.id]

    def told_apart_by_year(self, film: Film) -> bool:
        """'Title (year)' names exactly this film among the films TMDB returned."""
        twins = self.twins.get(film.id)
        return twins is not None and all(t["year"] not in (None, film.year) for t in twins)

    def credits_of(self, movie_id: int) -> Credits | None:
        verified = next((f for f in self.films if f.id == movie_id), None)
        if verified:
            return verified.credits
        if movie_id not in self.twin_credits:
            if self.twin_budget <= 0:
                return None
            self.twin_budget -= 1
            try:
                data = movies.movie_base(movie_id)
                self.twin_credits[movie_id] = read_credits(data["credits"])
            except TmdbError:
                self.twin_credits[movie_id] = None
        return self.twin_credits[movie_id]


def director_fact(film: Film, ctx: Context) -> dict | None:
    only = sole_director(film)
    if only is None or not ctx.told_apart_by_year(film):
        return None
    pool = [p for o in ctx.others(film) for p in (o.credits.directors or {}).values()]
    wrong = pick_people(ctx.rng, pool, {only.id}, film.credits.director_keys())
    if not wrong or leaks([only.name, *wrong], film.title):
        return None
    explanation = f"「{film.title}」({film.year})의 감독은 {only.name}입니다."
    return {"correct": only.name, "wrong": wrong, "explanation": explanation}


def actor_fact(film: Film, ctx: Context) -> dict | None:
    lead = lead_actors(film)
    if not lead or not ctx.told_apart_by_year(film):
        return None
    chosen = ctx.rng.choice(lead)
    pool = [p for o in ctx.others(film) for p in o.credits.top_cast[:5]]
    wrong = pick_people(ctx.rng, pool, set(film.credits.cast), film.credits.cast_keys())
    if not wrong or leaks([chosen.name, *wrong], film.title):
        return None
    return {"correct": chosen.name, "wrong": wrong,
            "explanation": f"「{film.title}」({film.year})의 출연 배우 중 한 명은 "
                           f"{chosen.name}입니다."}  # fmt: skip


def year_clue(film: Film, ctx: Context) -> str | None:
    """'<director> 감독 연출' or '<actor> 출연', when no other same-title film has that
    person in the same role (checked on credits, at most MAX_TWINS other films)."""
    twins = ctx.twins.get(film.id)
    if twins is None or len(twins) > MAX_TWINS:
        return None
    only = sole_director(film)
    options = [("director", only)] if only else []
    options += [("actor", p) for p in lead_actors(film)]
    for role, who in options:
        clear = True
        for twin in twins:
            other = ctx.credits_of(twin["id"])
            people = None if other is None else (
                other.directors if role == "director" else other.cast)  # fmt: skip
            if (
                people is None
                or who.id in people
                or who.keys & (other.director_keys() if role == "director" else other.cast_keys())
            ):
                clear = False
                break
        if clear:
            return f"{who.name} 감독 연출" if role == "director" else f"{who.name} 출연"
    return None


def release_year_fact(film: Film, ctx: Context) -> dict | None:
    latest = int(clock.kst_today()[:4]) + 1
    near = [y for y in range(film.year - 4, film.year + 5) if y != film.year and y <= latest]
    if len(near) < 3:
        return None
    clue = year_clue(film, ctx)
    if clue is None:
        return None
    correct = f"{film.year}년"
    wrong = [f"{y}년" for y in ctx.rng.sample(near, 3)]
    if leaks([correct, *wrong], film.title, clue):
        return None
    explanation = f"{clue} 영화 「{film.title}」의 원본 개봉일은 {film.release_date}입니다."
    return {"correct": correct, "wrong": wrong, "credit_clue": clue, "explanation": explanation}


def genre_fact(film: Film, ctx: Context) -> dict | None:
    if not ctx.told_apart_by_year(film):
        return None
    own = [g for g in film.genre_ids if g != ctx.requested] or film.genre_ids
    correct = ctx.names[ctx.rng.choice(own)]
    outside = [g for g in ctx.names if g not in film.genre_ids]
    if len(outside) < 3:
        return None
    wrong = [ctx.names[g] for g in ctx.rng.sample(outside, 3)]
    if leaks([correct, *wrong], film.title):
        return None
    listed = ", ".join(ctx.names[g] for g in film.genre_ids)
    return {"correct": correct, "wrong": wrong,
            "explanation": f"「{film.title}」({film.year})의 장르는 {listed}입니다."}  # fmt: skip


def title_fact(film: Film, ctx: Context) -> dict | None:
    only = sole_director(film)
    if only is None:
        return None
    clue = f"{only.name} 감독이 연출한 {film.year}년 개봉 영화"
    seen, wrong = {norm(film.title)}, []
    for other in ctx.rng.sample(ctx.others(film), len(ctx.others(film))):
        directors = other.credits.directors
        # Unique answer: no other option was (or may have been) directed by that person.
        if directors is None or only.id in directors or only.keys & other.credits.director_keys():
            continue
        if norm(other.title) in seen:
            continue
        seen.add(norm(other.title))
        wrong.append(other.title)
        if len(wrong) == 3:
            break
    if len(wrong) < 3 or leaks([film.title, *wrong], clue):
        return None
    return {"correct": film.title, "wrong": wrong, "clue": clue,
            "explanation": f"{clue}는 「{film.title}」입니다."}  # fmt: skip


BUILDERS = {
    "director": director_fact,
    "actor": actor_fact,
    "release_year": release_year_fact,
    "genre": genre_fact,
    "title": title_fact,
}


def question_key(category: str, film: Film, built: dict) -> tuple:
    """What Game's public question would say: two facts with one key would ask the same."""
    if category == "title":
        return (category, built["clue"])
    if category == "release_year":
        return (category, norm(film.title), built["credit_clue"])
    return (category, norm(film.title), film.year)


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


def same_titles(film: Film) -> list[dict]:
    """Other films TMDB lists under exactly this title (search page 1, list cache)."""
    data = movies.get_list("/search/movie", {**SEARCH, "query": film.title}, 1)
    out = []
    for raw in movies.results(data):
        try:
            other = movies.parse_movie(raw)
        except TmdbError:
            continue
        if other["id"] != film.id and norm(spaced(other["title"]) or "") == norm(film.title):
            date = other["release_date"]
            out.append({"id": other["id"], "year": int(date[:4]) if date else None})
    return out


def quiz_facts(
    genre_names: dict[int, str],
    genre_id: int | None,
    count: int,
    rng: random.Random | None = None,
    pool_ids: list[int] | None = None,
) -> list[dict]:
    """pool_ids: ask only about these titles (the user's watched list) instead of discover."""
    rng = rng or random.Random()
    listed = pool_films(genre_id, rng) if pool_ids is None else [{"id": i} for i in pool_ids]
    chosen = rng.sample(listed, min(len(listed), DETAIL_LIMIT))
    looked = list(movies._pool.map(lambda m: movies._safe(movies.movie_base, m["id"]), chosen))
    failures = [r for r in looked if isinstance(r, TmdbError) and r.status != 404]
    films = [
        f
        for f in (film_of(r, genre_names) for r in looked if not isinstance(r, TmdbError))
        if f and (genre_id is None or genre_id in f.genre_ids)
    ]
    searched = list(movies._pool.map(lambda f: movies._safe(same_titles, f), films))
    failures += [r for r in searched if isinstance(r, TmdbError)]
    ctx = Context(
        rng=rng,
        films=films,
        names=genre_names,
        requested=genre_id,
        twins={
            f.id: (None if isinstance(s, TmdbError) else s)
            for f, s in zip(films, searched, strict=True)
        },  # fmt: skip
    )
    facts, used, uses, asked = [], set(), Counter(), set()
    for _ in range(PER_CATEGORY):
        for category in CATEGORIES:
            # Prefer films not used yet, so one game does not keep asking about one film.
            for film in sorted(films, key=lambda f: uses[f.id]):
                if (film.id, category) in used:
                    continue
                built = BUILDERS[category](film, ctx)
                if not built or question_key(category, film, built) in asked:
                    continue
                options, correct_id = candidates(rng, built["correct"], built["wrong"])
                texts = [norm(c["text"]) for c in options]
                if len(set(texts)) != 4 or not all(texts):
                    continue
                facts.append({
                    "fact_id": f"fact-{len(facts) + 1:03d}",
                    "movie_id": film.id,
                    "movie_title": film.title,
                    "release_year": film.year,
                    "genre_ids": film.genre_ids,
                    "category": category,
                    "title_clue": built.get("clue"),
                    "credit_clue": built.get("credit_clue"),
                    "correct_candidate_id": correct_id,
                    "candidates": options,
                    "explanation": built["explanation"],
                })  # fmt: skip
                used.add((film.id, category))
                uses[film.id] += 1
                asked.add(question_key(category, film, built))
                break
    if len(facts) < count:
        if failures and len(failures) * 2 >= len(chosen) + len(films):
            raise failures[0]  # mostly an outage, not a lack of data: 502/503
        raise ApiError(409, "QUIZ_FACTS_INSUFFICIENT", "퀴즈를 만들 영화 정보가 부족합니다.")
    return facts
