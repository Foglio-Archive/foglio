"""Import every model so Base.metadata (and Alembic) sees all 15 tables."""

from app.models.auth import EmailOtp, Session, User
from app.models.catalog import Genre, Provider, UserGenre, UserProvider
from app.models.movies import Movie, MovieCredit, MovieGenre, Person
from app.models.notifications import BatchState, Notification
from app.models.records import FavoriteArtist, UserMovieRecord

__all__ = [
    "BatchState",
    "EmailOtp",
    "FavoriteArtist",
    "Genre",
    "Movie",
    "MovieCredit",
    "MovieGenre",
    "Notification",
    "Person",
    "Provider",
    "Session",
    "User",
    "UserGenre",
    "UserMovieRecord",
    "UserProvider",
]
