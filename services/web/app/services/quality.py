"""Content quality for recommendation-type lists (FGL-06-B-R3, policy A).

Pure checks on a parse_movie() dict: no DB, no HTTP, no user data. Information lists
(trending, now playing, upcoming, artists) and search / personal records do not use this.
"""

import re

from app.services.movies import _IMAGE_PATH

RECOMMENDATION_MIN_VOTES = 100  # TMDB vote_count, not the rating itself
# ponytail: "has a Hangul syllable" is a heuristic for "translated into Korean", not a
# translation-quality check; a Korean overview mixed with another language passes.
_HANGUL = re.compile(r"[가-힣]")


def contains_hangul(value: object) -> bool:
    return isinstance(value, str) and bool(_HANGUL.search(value))


def recommendable(movie: dict, *, min_votes: int = RECOMMENDATION_MIN_VOTES) -> bool:
    """Policy A: titled, TMDB poster path, Korean overview, at least min_votes votes (100;
    upcoming passes 0 because unreleased films have few or no votes yet).

    Id and adult checks stay in parse_movie() / unique_movies(); a non-Korean title (WALL·E,
    1917) is fine when the overview is Korean. vote_count is parse_movie's (non-int -> 0).
    """
    poster = movie["poster_path"]
    return (
        bool(movie["title"])
        and isinstance(poster, str)
        and bool(_IMAGE_PATH.match(poster))
        and contains_hangul(movie["overview"])
        and movie["vote_count"] >= min_votes
    )
