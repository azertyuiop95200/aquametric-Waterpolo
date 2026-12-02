from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from db import Base


class MatchStatCoding(Base):
    """Codage statistique d'un match (une ligne par match, CSV normalisé).

    Table nouvelle : créée par Base.metadata.create_all sans migration des tables existantes.
    """

    __tablename__ = "match_stat_codings"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    csv_text: Mapped[str] = mapped_column(Text, default="")
    team_a: Mapped[str] = mapped_column(String(80), default="")
    team_b: Mapped[str] = mapped_column(String(80), default="")
    category: Mapped[str] = mapped_column(String(20), default="femmes")
    event_count: Mapped[int] = mapped_column(Integer, default=0)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class MatchBoxScore(Base):
    """Feuille de match en totaux par joueuse (importée), sans chronologie. Table nouvelle (create_all)."""

    __tablename__ = "match_box_scores"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    csv_text: Mapped[str] = mapped_column(Text, default="")
    player_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class MatchYoutubeParts(Base):
    """Liens YouTube d'un match découpé en plusieurs vidéos (JSON ordonné, durées relevées par le lecteur).

    Table nouvelle (create_all). Rien n'est téléchargé : chaque partie est lue dans le lecteur YouTube.
    """

    __tablename__ = "match_youtube_parts"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    parts_json: Mapped[str] = mapped_column(Text, default="[]")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
