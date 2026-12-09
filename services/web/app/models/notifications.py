from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("artist_reason IN (0, 1)", name="artist_reason"),
        CheckConstraint("watchlist_reason IN (0, 1)", name="watchlist_reason"),
        CheckConstraint("artist_reason + watchlist_reason >= 1", name="has_reason"),
        UniqueConstraint("user_id", "movie_id"),
        Index("idx_notifications_user_created", "user_id", text("created_at DESC")),
        Index("idx_notifications_user_read_created", "user_id", "read_at", text("created_at DESC")),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, ForeignKey("users.id", ondelete="CASCADE"))
    movie_id: Mapped[int] = mapped_column(Integer, ForeignKey("movies.id", ondelete="RESTRICT"))
    artist_reason: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    watchlist_reason: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    created_at: Mapped[str] = mapped_column(Text)
    read_at: Mapped[str | None] = mapped_column(Text)


class BatchState(Base):
    __tablename__ = "batch_state"

    job_name: Mapped[str] = mapped_column(Text, primary_key=True)
    last_success_date: Mapped[str | None] = mapped_column(Text)
    lease_until: Mapped[str | None] = mapped_column(Text)
    lease_token: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(Text)
