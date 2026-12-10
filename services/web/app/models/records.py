from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

# One row per (user, movie): watched XOR bookmarked. A watched row *is* the ticket;
# the rating is its attribute. See 04. SQLite DB 설계 §4.4.
STATUS_SHAPE = """
(status = 'watched' AND bookmarked_at IS NULL
  AND ticket_id IS NOT NULL AND ticket_number IS NOT NULL
  AND watched_at IS NOT NULL AND watched_date IS NOT NULL)
OR
(status = 'bookmarked' AND bookmarked_at IS NOT NULL
  AND ticket_id IS NULL AND ticket_number IS NULL
  AND watched_at IS NULL AND watched_date IS NULL
  AND rating_half IS NULL)
"""


class UserMovieRecord(Base):
    __tablename__ = "user_movie_records"
    __table_args__ = (
        CheckConstraint("status IN ('watched', 'bookmarked')", name="status"),
        CheckConstraint("ticket_number > 0", name="ticket_number"),
        CheckConstraint(
            "rating_half IS NULL OR "
            "(typeof(rating_half) = 'integer' AND rating_half BETWEEN 1 AND 10)",
            name="rating_half",
        ),
        CheckConstraint(STATUS_SHAPE, name="status_shape"),
        UniqueConstraint("user_id", "ticket_number"),
        Index(
            "idx_records_watched",
            "user_id",
            "status",
            text("watched_date DESC"),
            text("watched_at DESC"),
            "movie_id",
        ),
        Index("idx_records_bookmarked", "user_id", "status", text("bookmarked_at DESC")),
        Index("idx_records_movie_status", "movie_id", "status"),
    )

    user_id: Mapped[str] = mapped_column(
        Text, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    movie_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("movies.id", ondelete="RESTRICT"), primary_key=True
    )
    status: Mapped[str] = mapped_column(Text)
    bookmarked_at: Mapped[str | None] = mapped_column(Text)
    ticket_id: Mapped[str | None] = mapped_column(Text, unique=True)
    ticket_number: Mapped[int | None] = mapped_column(Integer)
    watched_at: Mapped[str | None] = mapped_column(Text)
    watched_date: Mapped[str | None] = mapped_column(Text)
    rating_half: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[str] = mapped_column(Text)


class FavoriteArtist(Base):
    __tablename__ = "favorite_artists"
    __table_args__ = (
        Index("idx_favorite_artists_user_added", "user_id", text("added_at DESC")),
        Index("idx_favorite_artists_person_user", "person_id", "user_id"),
    )

    user_id: Mapped[str] = mapped_column(
        Text, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    person_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("people.id", ondelete="RESTRICT"), primary_key=True
    )
    added_at: Mapped[str] = mapped_column(Text)
