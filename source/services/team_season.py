"""Season view of one team: next match by today's date, played results, pending results."""
from __future__ import annotations

from datetime import datetime

FR_DAYS = {"Monday": "Lundi", "Tuesday": "Mardi", "Wednesday": "Mercredi", "Thursday": "Jeudi",
           "Friday": "Vendredi", "Saturday": "Samedi", "Sunday": "Dimanche"}
FR_STATUS = {"finished": "Terminé", "scheduled": "À venir", "result_pending": "Résultat à récupérer",
             "live": "En cours", "postponed": "Reporté", "cancelled": "Annulé", "provisional": "Date provisoire"}


def _start(fixture) -> datetime | None:
    raw = (getattr(fixture, "start_text", "") or "").strip()
    for fmt, size in (("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return datetime.strptime(raw[:size], fmt)
        except ValueError:
            continue
    return None


def fr_date(start_text: str | None, with_time: bool = True) -> str:
    raw = (start_text or "").strip()
    import re
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})(?:\s+(\d{2}:\d{2}))?", raw)
    if m:
        raw = f"{m.group(3)}-{m.group(2)}-{m.group(1)} {m.group(4) or '00:00'}"
    try:
        dt = datetime.strptime(raw[:16], "%Y-%m-%d %H:%M")
        has_time = dt.hour or dt.minute
    except ValueError:
        try:
            dt = datetime.strptime(raw[:10], "%Y-%m-%d")
            has_time = False
        except ValueError:
            return raw or "Date à confirmer"
    days = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]
    label = f"{days[dt.weekday()]} {dt:%d/%m/%Y}"
    return f"{label} · {dt:%H:%M}" if with_time and has_time else label


def effective_status(fixture, now: datetime | None = None) -> str:
    if fixture.home_score is not None and fixture.away_score is not None:
        return "finished"
    status = (fixture.status or "scheduled").lower()
    if status in {"postponed", "cancelled"}:
        return status
    start = _start(fixture)
    if start and start < (now or datetime.now()):
        return "result_pending"
    return "provisional" if status == "provisional" else "scheduled"


def season_view(fixtures, team_key: str, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    key = team_key.lower()
    ordered = sorted(fixtures, key=lambda f: (_start(f) or datetime.max))
    played, pending, upcoming = [], [], []
    won = lost = drawn = gf = ga = 0
    for f in ordered:
        status = effective_status(f, now)
        home = key in (f.home_team or "").lower()
        if status == "finished":
            us, them = (f.home_score, f.away_score) if home else (f.away_score, f.home_score)
            gf += us
            ga += them
            outcome = "V" if us > them else ("D" if us < them else "N")
            won += outcome == "V"
            lost += outcome == "D"
            drawn += outcome == "N"
            played.append(dict(fixture=f, home=home, us=us, them=them, outcome=outcome))
        elif status == "result_pending":
            pending.append(dict(fixture=f, home=home))
        elif status not in {"cancelled"}:
            upcoming.append(dict(fixture=f, home=home))
    return dict(
        ordered=[dict(fixture=f, status=effective_status(f, now), home=key in (f.home_team or "").lower(), round=i)
                 for i, f in enumerate(ordered, start=1)],
        next=upcoming[0] if upcoming else None,
        upcoming=upcoming, played=played, pending=pending,
        record=dict(played=len(played), won=won, lost=lost, drawn=drawn, goals_for=gf, goals_against=ga,
                    points=3 * won + drawn),
    )
