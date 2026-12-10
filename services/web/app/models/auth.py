from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("avatar_id BETWEEN 1 AND 8", name="avatar_id"),
        CheckConstraint("onboarding_completed IN (0, 1)", name="onboarding_completed"),
        CheckConstraint("next_ticket_no >= 1", name="next_ticket_no"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    email: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    nickname: Mapped[str] = mapped_column(Text)
    avatar_id: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    onboarding_completed: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    next_ticket_no: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    created_at: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(Text)


class Session(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        Index("idx_sessions_user_expires", "user_id", "expires_at"),
        Index("idx_sessions_expires", "expires_at"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    created_at: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[str] = mapped_column(Text)
    revoked_at: Mapped[str | None] = mapped_column(Text)


class EmailOtp(Base):
    """Pre-registration challenge: intentionally no FK to users."""

    __tablename__ = "email_otps"
    __table_args__ = (
        CheckConstraint("attempts BETWEEN 0 AND 5", name="attempts"),
        Index("idx_email_otps_email_created", "email", text("created_at DESC")),
        Index("idx_email_otps_expires", "expires_at"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    email: Mapped[str] = mapped_column(Text)
    code_mac: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[str] = mapped_column(Text)
    resend_after: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    verified_at: Mapped[str | None] = mapped_column(Text)
    invalidated_at: Mapped[str | None] = mapped_column(Text)
    proof_hash: Mapped[str | None] = mapped_column(Text, unique=True)
    proof_expires_at: Mapped[str | None] = mapped_column(Text)
    consumed_at: Mapped[str | None] = mapped_column(Text)
