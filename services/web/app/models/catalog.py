from sqlalchemy import CheckConstraint, ForeignKey, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Genre(Base):
    __tablename__ = "genres"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name_ko: Mapped[str] = mapped_column(Text)
    name_en: Mapped[str] = mapped_column(Text)


class Provider(Base):
    __tablename__ = "providers"
    __table_args__ = (
        CheckConstraint("available_for_filter IN (0, 1)", name="available_for_filter"),
    )

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    tmdb_provider_ids_json: Mapped[str] = mapped_column(Text, server_default=text("'[]'"))
    logo_path: Mapped[str | None] = mapped_column(Text)
    available_for_filter: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class UserGenre(Base):
    __tablename__ = "user_genres"

    user_id: Mapped[str] = mapped_column(
        Text, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    genre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("genres.id", ondelete="RESTRICT"), primary_key=True
    )


class UserProvider(Base):
    __tablename__ = "user_providers"

    user_id: Mapped[str] = mapped_column(
        Text, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    provider_code: Mapped[str] = mapped_column(
        Text, ForeignKey("providers.code", ondelete="RESTRICT"), primary_key=True
    )
