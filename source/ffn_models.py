"""Tables filled by the FFN water-polo results feed (waterpolo.ffnatation.fr)."""
from datetime import datetime, timezone

from sqlalchemy import String, Integer, DateTime, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from db import Base


class OfficialMatchDetail(Base):
    """Quarter scores and referees of one official match (keyed like OfficialFixture.external_key)."""

    __tablename__ = "official_match_details"
    id: Mapped[int] = mapped_column(primary_key=True)
    external_key: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    home_periods: Mapped[str] = mapped_column(String(120), default="")  # "4-6-2-5"
    away_periods: Mapped[str] = mapped_column(String(120), default="")
    shootout: Mapped[str] = mapped_column(String(40), default="")
    referees: Mapped[str] = mapped_column(Text, default="")
    source_url: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class OfficialPlayerMatchStat(Base):
    """One player line of an official match sheet: goals, penalty goals, exclusions."""

    __tablename__ = "official_player_match_stats"
    __table_args__ = (UniqueConstraint("external_key", "team_name", "player_name", name="uq_official_player_match"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    external_key: Mapped[str] = mapped_column(String(255), index=True)
    competition: Mapped[str] = mapped_column(String(180), index=True, default="")
    season: Mapped[str] = mapped_column(String(40), index=True, default="")
    team_name: Mapped[str] = mapped_column(String(180), default="")
    player_name: Mapped[str] = mapped_column(String(180), default="")
    cap_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    goals: Mapped[int] = mapped_column(Integer, default=0)
    penalty_goals: Mapped[int] = mapped_column(Integer, default=0)
    exclusions: Mapped[int] = mapped_column(Integer, default=0)
    penalties_conceded: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
