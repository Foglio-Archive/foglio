from sqlalchemy import CheckConstraint, Float, ForeignKey, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Movie(Base):
    """Minimal TMDB snapshot needed for tickets and reports."""

    __tablename__ = "movies"
    __table_args__ = (
        CheckConstraint("runtime_minutes >= 0", name="runtime_minutes"),
        CheckConstraint("rating_10 BETWEEN 0 AND 10", name="rating_10"),
        CheckConstraint("vote_count >= 0", name="vote_count"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    title: Mapped[str] = mapped_column(Text)
    original_title: Mapped[str] = mapped_column(Text)
    release_date: Mapped[str | None] = mapped_column(Text)
    kr_release_date: Mapped[str | None] = mapped_column(Text)
    poster_path: Mapped[str | None] = mapped_column(Text)
    backdrop_path: Mapped[str | None] = mapped_column(Text)
    overview: Mapped[str | None] = mapped_column(Text)
    runtime_minutes: Mapped[int | None] = mapped_column(Integer)
    rating_10: Mapped[float | None] = mapped_column(Float)
    vote_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    popularity: Mapped[float | None] = mapped_column(Float)
    primary_genre_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("genres.id", ondelete="SET NULL")
    )
    certification: Mapped[str | None] = mapped_column(Text)
    metadata_updated_at: Mapped[str] = mapped_column(Text)


class Person(Base):
    __tablename__ = "people"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(Text)
    original_name: Mapped[str | None] = mapped_column(Text)
    profile_path: Mapped[str | None] = mapped_column(Text)
    metadata_updated_at: Mapped[str] = mapped_column(Text)


class MovieGenre(Base):
    __tablename__ = "movie_genres"
    __table_args__ = (
        CheckConstraint("position >= 0", name="position"),
        Index("idx_movie_genres_genre_movie", "genre_id", "movie_id"),
    )

    movie_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("movies.id", ondelete="CASCADE"), primary_key=True
    )
    genre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("genres.id", ondelete="RESTRICT"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer)


class MovieCredit(Base):
    __tablename__ = "movie_credits"
    __table_args__ = (
        CheckConstraint("role IN ('actor', 'director', 'other')", name="role"),
        CheckConstraint("cast_order >= 0", name="cast_order"),
        Index("idx_movie_credits_person_movie_role", "person_id", "movie_id", "role"),
    )

    movie_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("movies.id", ondelete="CASCADE"), primary_key=True
    )
    person_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("people.id", ondelete="RESTRICT"), primary_key=True
    )
    role: Mapped[str] = mapped_column(Text, primary_key=True)
    cast_order: Mapped[int | None] = mapped_column(Integer)
