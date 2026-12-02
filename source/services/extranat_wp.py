"""FFN Extranat — official national scorer rankings (water-polo).

https://www.extranat.fr/waterpolo/cgi-bin/wp_buteur.php is a public form:
season (2027 = 2026-2027), owner (1725 = FF Natation) and championship. The
answer is a <table class="classement"> with rank, "SURNAME First (birth year)",
nationality, club and goals, for every scorer of the championship, updated in
real time from the electronic match sheets (penalty-phase goals included).
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Callable

from bs4 import BeautifulSoup

SCORERS_URL = "https://www.extranat.fr/waterpolo/cgi-bin/wp_buteur.php"
FFN_OWNER = "1725"
USER_AGENT = "Allenwise/1.0 (+water-polo statistics)"
DELAY = float(os.getenv("EXTRANAT_DELAY", "1.5"))
PARSER_KIND = "extranat_wp_scorers"
SOURCE_NAME = "FFN Extranat — classements officiels des buteuses"
ARCHIVE_FILE = Path(__file__).resolve().parents[1] / "data" / "ffn_archive" / "extranat_scorers.json"


def competition_label(label: str) -> str | None:
    low = (label or "").lower()
    if "féminine" not in low and "feminine" not in low:
        return None
    if "elite" in low or "élite" in low:
        return "Elite Féminine"
    if re.search(r"\b(n1|nationale 1)\b", low):
        return "Nationale 1 Féminine"
    if "coupe de la f" in low:
        return "Coupe de la Fédération Féminine"
    return None


def season_from_code(code: str | int) -> str:
    y = int(code)
    return f"{y - 1}-{y}"


def parse_championships(html: str) -> list[dict]:
    soup = BeautifulSoup(html or "", "html.parser")
    out = []
    for opt in soup.find_all("option", attrs={"name": "championnat"}):
        if opt.get("data-proprietaire") != FFN_OWNER:
            continue
        label = " ".join(opt.get_text(" ", strip=True).split())
        competition = competition_label(label)
        if not competition:
            continue
        out.append(dict(season_code=opt.get("data-saison"), value=opt.get("value"), label=label,
                        competition=competition, season=season_from_code(opt.get("data-saison"))))
    return out


NAME_RE = re.compile(r"^(?P<name>.+?)\s*\((?P<year>\d{4})\)\s*$")


def split_name(raw: str) -> tuple[str, int | None]:
    """'KILIC-PEGOURIE Elhyne (2007)' → ('Elhyne Kilic-Pegourie', 2007)."""
    raw = " ".join((raw or "").split())
    m = NAME_RE.match(raw)
    name, year = (m.group("name"), int(m.group("year"))) if m else (raw, None)
    words = name.split(" ")
    surname = []
    while words and words[0].isupper() and any(c.isalpha() for c in words[0]):
        surname.append(words.pop(0))
    title = lambda w: "-".join(p[:1] + p[1:].lower() for p in w.split("-"))
    full = " ".join(words + [title(w) for w in surname]) if words else " ".join(title(w) for w in surname)
    return full.strip(), year


def parse_scorers(html: str) -> list[dict]:
    from services.ffn_waterpolo import team_label

    soup = BeautifulSoup(html or "", "html.parser")
    table = soup.find("table", class_="classement")
    rows = []
    if not table:
        return rows
    for tr in table.find_all("tr"):
        cells = [" ".join(td.get_text(" ", strip=True).split()) for td in tr.find_all("td")]
        if len(cells) < 5:
            continue
        rank = re.match(r"(\d+)", cells[0])
        goals = re.match(r"(\d+)", cells[-1])
        if not rank or not goals:
            continue
        name, year = split_name(cells[1])
        rows.append(dict(position=int(rank.group(1)), player_name=name, birth_year=year,
                         nationality=cells[2] if len(cells) >= 5 else "", team_name=team_label(cells[-2]),
                         goals=int(goals.group(1))))
    return rows


def default_client():
    import httpx

    return httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": USER_AGENT})


def fetch_all(client=None, seasons: set[str] | None = None) -> dict:
    """{'Elite Féminine|2026-2027': [rows...], ...} for every women's FFN championship."""
    own = client is None
    client = client or default_client()
    try:
        form = client.get(SCORERS_URL)
        form.raise_for_status()
        result = {}
        for champ in parse_championships(form.text):
            if seasons and champ["season"] not in seasons:
                continue
            if DELAY:
                time.sleep(DELAY)
            r = client.post(SCORERS_URL, data={"liste_saison": champ["season_code"], "liste_proprietaire": FFN_OWNER,
                                               "liste_championnat": champ["value"]})
            if r.status_code != 200:
                continue
            rows = parse_scorers(r.text)
            if rows:
                result[f"{champ['competition']}|{champ['season']}"] = rows
        return result
    finally:
        if own:
            client.close()


def write_scorers(db, source, rankings: dict) -> int:
    """Replace each championship's scorer table with the full official ranking."""
    from sqlalchemy import delete
    from scorer_models import OfficialScorerStanding

    count = 0
    for key, rows in rankings.items():
        competition, season = key.split("|", 1)
        db.execute(delete(OfficialScorerStanding).where(OfficialScorerStanding.competition == competition,
                                                        OfficialScorerStanding.season == season))
        db.flush()
        seen = set()
        for r in rows:
            ident = (r["player_name"], r["team_name"])
            if ident in seen:
                continue
            seen.add(ident)
            db.add(OfficialScorerStanding(
                source_id=source.id, competition=competition, season=season, category="Women", country="France",
                level="N1" if "Nationale" in competition else ("Coupe" if "Coupe" in competition else "Elite"),
                position=r["position"], player_name=r["player_name"], team_name=r["team_name"], goals=r["goals"],
                matches_played=None, penalties=None, non_penalty_goals=None, goals_per_match=None,
                coverage_label="official_full_ranking", source_url=SCORERS_URL, source_quality="official"))
            count += 1
    db.commit()
    return count


def enrich_rosters(db, rankings: dict, current_season: str) -> int:
    """Scorers of the current season are confirmed players of their club; birth year and
    nationality from the official ranking fill the player cards."""
    from sqlalchemy import select
    from models import ScoutingPlayer, ScoutingTeam
    from services.ffn_waterpolo import _name_key, same_team

    clubs = db.scalars(select(ScoutingTeam).where(ScoutingTeam.team_type == "club")).all()
    touched = 0
    for key, rows in rankings.items():
        competition, season = key.split("|", 1)
        if season != current_season or "Coupe" in competition:
            continue
        for r in rows:
            team = next((t for t in clubs if (t.category or "Women") == "Women" and same_team(t.name, r["team_name"])), None)
            if not team:
                team = ScoutingTeam(external_key=f"ffn-wp-team-{_name_key(r['team_name']).replace(' ', '-')}"[:250],
                                    name=r["team_name"], team_type="club", category="Women", country="France",
                                    competition=competition, season_label=season, priority=50,
                                    roster_status="current_confirmed_official_sheets")
                db.add(team)
                db.flush()
                clubs.append(team)
            players = db.scalars(select(ScoutingPlayer).where(ScoutingPlayer.scouting_team_id == team.id)).all()
            row = next((p for p in players if _name_key(p.name) == _name_key(r["player_name"])), None)
            if not row:
                row = ScoutingPlayer(scouting_team_id=team.id, name=r["player_name"], role="Poste à confirmer")
                db.add(row)
            row.birth_year = row.birth_year or r.get("birth_year")
            if r.get("nationality") and r["nationality"] != "FFN":
                row.nationality = row.nationality or r["nationality"]
            row.source_season = season
            row.current_status = "confirmed_current_season"
            if not row.note or "classement" in (row.note or "") or "feuille" not in (row.note or ""):
                row.note = f"{competition} {season} · {r['goals']} but{'s' if r['goals'] > 1 else ''} · {r['position']}e du classement officiel des buteuses"
            touched += 1
    db.commit()
    return touched


def load_archive(db, source) -> int:
    """Past seasons saved in the repository: loaded when nothing is stored yet."""
    from sqlalchemy import select
    from scorer_models import OfficialScorerStanding

    if not ARCHIVE_FILE.exists():
        return 0
    data = json.loads(ARCHIVE_FILE.read_text(encoding="utf-8"))
    missing = {}
    for key, rows in (data.get("rankings") or {}).items():
        competition, season = key.split("|", 1)
        exists = db.scalar(select(OfficialScorerStanding.id).where(
            OfficialScorerStanding.competition == competition, OfficialScorerStanding.season == season,
            OfficialScorerStanding.coverage_label == "official_full_ranking").limit(1))
        if not exists:
            missing[key] = rows
    return write_scorers(db, source, missing) if missing else 0


def current_season_label(today=None) -> str:
    from datetime import date

    today = today or date.today()
    y = today.year if today.month >= 8 else today.year - 1
    return f"{y}-{y + 1}"


def refresh(db, source, client=None) -> int:
    """Live: current season every run, past seasons once (archive or network)."""
    from sqlalchemy import select
    from scorer_models import OfficialScorerStanding

    load_archive(db, source)
    current = current_season_label()
    have_past = db.scalar(select(OfficialScorerStanding.id).where(
        OfficialScorerStanding.coverage_label == "official_full_ranking",
        OfficialScorerStanding.season != current).limit(1)) is not None
    rankings = fetch_all(client, seasons=None if not have_past else {current})
    if not rankings:
        raise RuntimeError("Extranat : aucun classement reçu")
    count = write_scorers(db, source, rankings)
    try:
        enrich_rosters(db, rankings, current)
    except Exception:
        db.rollback()
    return count


def source_spec() -> dict:
    return dict(name=SOURCE_NAME, provider="FFN", region="France", url=SCORERS_URL, parser_kind=PARSER_KIND,
                refresh_interval_hours=3)
