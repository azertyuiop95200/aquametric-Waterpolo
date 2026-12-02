"""FFN water-polo results feed (waterpolo.ffnatation.fr).

The FFN publishes every championship on a tournament site:
  /en/tournament/<id>/summary   → latest/next matches + top scorers
  /en/tournament/<id>/ranking   → standings table
  /en/tournament/<id>/calendar/<phase>[/<round>] → fixtures of each round
  /en/tournament/<id>/match/<mid>/results → match sheet (periods, players G/GS/GE/GP/E/P)

We always read the English pages so dates are mm/dd/yyyy. Parsers are pure
functions over HTML (tested offline); ``refresh_ffn_source`` does the I/O.
Nothing is invented: a match without a published score stays without score.
"""
from __future__ import annotations

import os
import re
import time
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable

from bs4 import BeautifulSoup
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

BASE = "https://waterpolo.ffnatation.fr"
USER_AGENT = "Allenwise/1.0 (+water-polo statistics; contact via site)"
REQUEST_TIMEOUT = float(os.getenv("FFN_HTTP_TIMEOUT", "15"))
MAX_SHEETS_PER_RUN = int(os.getenv("FFN_MAX_SHEETS_PER_RUN", "80"))
SHEETS_PER_API_RUN = int(os.getenv("FFN_SHEETS_PER_RUN", "4"))
MAX_CALENDAR_PAGES = int(os.getenv("FFN_MAX_CALENDAR_PAGES", "40"))
POLITE_DELAY = float(os.getenv("FFN_POLITE_DELAY", "1.0"))

# (tournament id, competition label used across Allenwise, season)
DEFAULT_TOURNAMENTS = [
    (1340059, "Elite Féminine", "2026-2027"),
    (1340060, "Nationale 1 Féminine", "2026-2027"),
]

PARSER_KIND = "ffn_wp_tournament"


def configured_tournaments() -> list[tuple[int, str, str]]:
    raw = os.getenv("FFN_WP_TOURNAMENTS", "").strip()
    if not raw:
        return list(DEFAULT_TOURNAMENTS)
    out = []
    for chunk in raw.split(";"):
        parts = [p.strip() for p in chunk.split(":")]
        if len(parts) == 3 and parts[0].isdigit():
            out.append((int(parts[0]), parts[1], parts[2]))
    return out or list(DEFAULT_TOURNAMENTS)


def source_specs() -> list[dict]:
    return [
        dict(
            name=f"FFN — {label} {season} (résultats officiels)",
            provider="FFN",
            region="France",
            url=f"{BASE}/en/tournament/{tid}/summary",
            parser_kind=PARSER_KIND,
            refresh_interval_hours=3,
        )
        for tid, label, season in configured_tournaments()
    ]


def tournament_for_url(url: str) -> tuple[int, str, str] | None:
    m = re.search(r"/tournament/(\d+)", url or "")
    if not m:
        return None
    tid = int(m.group(1))
    for item in configured_tournaments():
        if item[0] == tid:
            return item
    return None


# ---------------------------------------------------------------- text helpers
_DASHES = "‐‑‒–—―-"
LINK_WORDS = {"look", "voir", "ver", "veure", "see", "vs", "v", "-", "—"}


def _norm(value: str) -> str:
    value = unicodedata.normalize("NFD", (value or "").lower())
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


LEADING_LINK = re.compile(r"^(?:look|voir|ver|veure|see)\s+", re.I)


def clean_text(value: str) -> str:
    value = " ".join((value or "").replace("\xa0", " ").split())
    value = LEADING_LINK.sub("", value)
    # Logo alt text often duplicates the name: "Sophie LIAGRESophie LIAGRE".
    half = len(value) // 2
    if len(value) >= 6 and len(value) % 2 == 0 and value[:half] == value[half:]:
        value = value[:half]
    m = re.match(r"^(.{3,}?)\s+\1$", value)
    if m:
        value = m.group(1)
    return value.strip()


CANONICAL_TEAMS = {
    "lille uc metropole water polo": "Lille UC Métropole Water-Polo",
    "granville waterpolo": "Granville Waterpolo",
    "granville water polo": "Granville Waterpolo",
    "union st bruno bordeaux": "Union St-Bruno Bordeaux",
    "olympic nice natation": "Olympic Nice Natation",
    "taverny sports nautiques 95": "Taverny Sports Nautiques 95",
    "taverny sn 95": "Taverny Sports Nautiques 95",
    "toulon waterpolo": "Toulon Waterpolo",
    "sporting club des nageurs de choisy le roi": "Sporting Club des Nageurs de Choisy le Roi",
    "paris water polo": "Paris Water-Polo",
    "cercle des nageurs de marseille": "Cercle des Nageurs de Marseille",
    "grand nancy aquatique club": "Grand Nancy Aquatique Club",
}
_SMALL = {"de", "des", "du", "la", "le", "les", "et", "d", "l", "sur", "en"}
_KEEP_UPPER = {"uc", "sn", "ca", "cn", "cnm", "ac", "as", "us", "sc", "wp", "rc", "nca", "asptt", "ol", "ec", "es", "cs", "ssn", "sco", "aac"}


def team_label(raw: str) -> str:
    text = clean_text(raw)
    key = _norm(text)
    if key in CANONICAL_TEAMS:
        return CANONICAL_TEAMS[key]
    if text and text == text.upper() and any(c.isalpha() for c in text):
        words = []
        for i, word in enumerate(text.split(" ")):
            parts = []
            for part in word.split("-"):
                low = part.lower()
                if low in _KEEP_UPPER:
                    parts.append(part.upper())
                elif i > 0 and low in _SMALL:
                    parts.append(low)
                else:
                    parts.append(low[:1].upper() + low[1:])
            words.append("-".join(parts))
        text = " ".join(words)
    return text


def same_team(a: str, b: str) -> bool:
    na, nb = _norm(team_label(a)), _norm(team_label(b))
    return bool(na) and (na == nb or na in nb or nb in na)


def _int(value: str) -> int | None:
    value = (value or "").strip()
    if re.fullmatch(r"[+-]?\d+", value):
        return int(value)
    return None


def _is_dash(value: str) -> bool:
    v = (value or "").strip()
    return bool(v) and all(ch in _DASHES for ch in v)


DATE_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(\d{1,2}):(\d{2}))?")
TIME_RE = re.compile(r"(\d{1,2}):(\d{2})\s*GMT")


def parse_us_date(text: str) -> str | None:
    """'Sat, 12/05/2026 19:00 GMT+1' → '2026-12-05 19:00' (English pages are mm/dd)."""
    m = DATE_RE.search(text or "")
    if not m:
        return None
    month, day, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if month > 12 and day <= 12:  # defensive: a dd/mm page slipped in
        month, day = day, month
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    hh, mm = m.group(4), m.group(5)
    if hh is None:
        t = TIME_RE.search(text or "")
        hh, mm = (t.group(1), t.group(2)) if t else ("00", "00")
    return f"{year:04d}-{month:02d}-{day:02d} {int(hh):02d}:{int(mm):02d}"


def _cells(row) -> list[str]:
    return [clean_text(c.get_text(" ", strip=True)) for c in row.find_all(["td", "th"], recursive=False)] or \
           [clean_text(c.get_text(" ", strip=True)) for c in row.find_all(["td", "th"])]


# ---------------------------------------------------------------- parsers
def parse_standings(html: str) -> list[dict]:
    """Standings table: [A/D] Pos | Name | Pts | Played | W | [D] | L | GF | GA | Diff."""
    soup = BeautifulSoup(html or "", "html.parser")
    rows: list[dict] = []
    for table in soup.find_all("table"):
        found = []
        for tr in table.find_all("tr"):
            cells = _cells(tr)
            name_idx = None
            for i, c in enumerate(cells):
                if _int(c) is None and _norm(c) not in LINK_WORDS and sum(ch.isalpha() for ch in c) >= 3:
                    name_idx = i
                    break
            if name_idx is None:
                continue
            before = [_int(c) for c in cells[:name_idx] if _int(c) is not None]
            after = [_int(c) for c in cells[name_idx + 1:] if _int(c) is not None]
            if len(after) < 7:
                continue
            if len(after) >= 8:  # draws column present
                pts, played, won, _drawn, lost, gf, ga, diff = after[:8]
            else:
                pts, played, won, lost, gf, ga, diff = after[:7]
            found.append(dict(
                position=before[-1] if before else len(found) + 1,
                team_name=team_label(cells[name_idx]),
                points=pts, played=played, won=won, lost=lost,
                goals_for=gf, goals_against=ga, goal_diff=diff,
            ))
        if len(found) >= 2:
            rows.extend(found)
            break
    return rows or _standings_from_tokens(soup)


def _standings_from_tokens(soup) -> list[dict]:
    """Fallback when the ranking is not an HTML table: Pos, Name, then 7-8 integers."""
    tokens = [clean_text(t) for t in soup.stripped_strings]
    tokens = [t for t in tokens if t and _norm(t) not in LINK_WORDS]
    rows, i = [], 0
    while i <= len(tokens) - 9:
        pos, name = _int(tokens[i]), tokens[i + 1]
        if pos is not None and 1 <= pos <= 30 and _int(name) is None and sum(c.isalpha() for c in name) >= 3:
            nums, j = [], i + 2
            while j < len(tokens) and _int(tokens[j]) is not None and len(nums) < 8:
                nums.append(_int(tokens[j]))
                j += 1
            for vals in ([nums[:8]] if len(nums) == 8 else []) + ([nums[:7]] if len(nums) >= 7 else []):
                if len(vals) == 8:
                    pts, played, won, _d, lost, gf, ga, diff = vals
                else:
                    pts, played, won, lost, gf, ga, diff = vals
                if gf - ga == diff and played >= won + lost:
                    rows.append(dict(position=pos, team_name=team_label(name), points=pts, played=played, won=won,
                                     lost=lost, goals_for=gf, goals_against=ga, goal_diff=diff))
                    i += 1 + len(vals)  # +1 more below: skip position, name and the values used
                    break
        i += 1
    return rows if len(rows) >= 2 else []


def parse_scorer_tables(html: str) -> list[list[dict]]:
    """Tables 'Name | Team | Value' on the summary page (goals, then penalty goals)."""
    soup = BeautifulSoup(html or "", "html.parser")
    tables = []
    for table in soup.find_all("table"):
        head = [_norm(c) for c in _cells(table.find("tr"))] if table.find("tr") else []
        if not head or not any(h in {"name", "nom", "nombre"} for h in head):
            continue
        if not any(h in {"value", "valeur", "valor", "total"} for h in head):
            continue
        if not any(h in {"team", "equipe", "equipo", "club"} for h in head):
            continue
        ni = next(i for i, h in enumerate(head) if h in {"name", "nom", "nombre"})
        ti = next(i for i, h in enumerate(head) if h in {"team", "equipe", "equipo", "club"})
        vi = next(i for i, h in enumerate(head) if h in {"value", "valeur", "valor", "total"})
        items = []
        for tr in table.find_all("tr")[1:]:
            cells = _cells(tr)
            if len(cells) <= max(ni, ti, vi):
                continue
            value = _int(cells[vi])
            if value is None or not cells[ni]:
                continue
            items.append(dict(player_name=display_name(cells[ni]), team_name=team_label(cells[ti]), value=value))
        if items:
            tables.append(items)
    return tables


MATCH_HREF = re.compile(r"/tournament/(\d+)/match/(\d+)/results")
CAL_HREF = re.compile(r"/tournament/(\d+)/calendar/\d+(?:/\d+)?")
SCORE_RE = re.compile(r"^\s*(\d{1,2})\s*[" + re.escape(_DASHES) + r":]\s*(\d{1,2})\s*$")


def discover_links(html: str, tournament_id: int) -> tuple[set[int], set[str]]:
    soup = BeautifulSoup(html or "", "html.parser")
    matches, calendars = set(), set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        m = MATCH_HREF.search(href)
        if m and int(m.group(1)) == tournament_id:
            matches.add(int(m.group(2)))
        c = CAL_HREF.search(href)
        if c and int(c.group(1)) == tournament_id:
            calendars.add(f"{BASE}/en{c.group(0)}")
    return matches, calendars


def parse_fixture_rows(html: str, tournament_id: int) -> dict[int, dict]:
    """Rows of the 'Team | Video | Date | Periods | Result' tables."""
    soup = BeautifulSoup(html or "", "html.parser")
    out: dict[int, dict] = {}
    for tr in soup.find_all("tr"):
        link = None
        for a in tr.find_all("a", href=True):
            m = MATCH_HREF.search(a["href"])
            if m and int(m.group(1)) == tournament_id:
                link = int(m.group(2))
                break
        if link is None:
            continue
        tds = tr.find_all("td")
        if not tds:
            continue
        names = []
        for s in tds[0].stripped_strings:
            s = clean_text(s)
            if not s or _norm(s) in LINK_WORDS or DATE_RE.search(s) or _int(s) is not None:
                continue
            if sum(ch.isalpha() for ch in s) < 3:
                continue
            if not any(same_team(s, n) for n in names):
                names.append(s)
        for img in tds[0].find_all("img"):
            alt = clean_text(img.get("alt") or img.get("title") or "")
            if alt and sum(ch.isalpha() for ch in alt) >= 3 and not any(same_team(alt, n) for n in names):
                names.append(alt)
        row_text = " ".join(clean_text(td.get_text(" ", strip=True)) for td in tds)
        item = dict(match_id=link, start_text=parse_us_date(row_text), home_score=None, away_score=None)
        if len(names) >= 2:
            item["home_team"], item["away_team"] = team_label(names[0]), team_label(names[1])
        result = clean_text(tds[-1].get_text(" ", strip=True))
        sm = SCORE_RE.match(result)
        if sm:
            item["home_score"], item["away_score"] = int(sm.group(1)), int(sm.group(2))
        out[link] = item
    return out


def parse_match_sheet(html: str) -> dict:
    """Match sheet: teams, date, periods per team, player lines (G, GP, E, P)."""
    soup = BeautifulSoup(html or "", "html.parser")
    title = ""
    for tag in (soup.find("h1"), soup.find("title")):
        if tag and ("—" in tag.get_text() or " - " in tag.get_text()):
            title = clean_text(tag.get_text(" ", strip=True))
            break
    home = away = ""
    if title:
        title = re.split(r"\s+\|\s+", title)[0]
        parts = re.split(r"\s+[—–]\s+|\s+-\s+", title, maxsplit=1)
        if len(parts) == 2:
            home, away = team_label(parts[0]), team_label(parts[1])
    text = clean_text(soup.get_text(" ", strip=True))
    sheet: dict = dict(home_team=home, away_team=away, start_text=parse_us_date(text),
                       home_periods=[], away_periods=[], shootout="", referees="", players=[])
    ref = re.search(r"Referees?\s+(.+?)\s+(?:Periods|Parcials|Parciales|Périodes)", text)
    if ref:
        sheet["referees"] = ref.group(1)[:300]

    period_rows = []
    for tr in soup.find_all("tr"):
        cells = _cells(tr)
        if len(cells) < 5:
            continue
        label, rest = cells[0], cells[1:]
        if not re.fullmatch(r"[A-Za-zÀ-ÿ0-9]{2,6}", label or ""):
            continue
        if all(_int(c) is not None or _is_dash(c) for c in rest) and sum(_int(c) is not None for c in rest) >= 4 and len(rest) <= 6:
            period_rows.append([_int(c) for c in rest])
        if len(period_rows) == 2:
            break
    if len(period_rows) == 2:
        hp, ap = period_rows
        sheet["home_periods"] = [v for v in hp[:4] if v is not None]
        sheet["away_periods"] = [v for v in ap[:4] if v is not None]
        if len(sheet["home_periods"]) == 4 and len(sheet["away_periods"]) == 4:
            sheet["home_score"] = sum(sheet["home_periods"])
            sheet["away_score"] = sum(sheet["away_periods"])
            extra_h = [v for v in hp[4:] if v is not None]
            extra_a = [v for v in ap[4:] if v is not None]
            if extra_h and extra_a and (extra_h[0] or extra_a[0]):
                sheet["shootout"] = f"{extra_h[0]}-{extra_a[0]}"

    side = 0
    for table in soup.find_all("table"):
        first = table.find("tr")
        if not first:
            continue
        head = [c.strip().upper() for c in _cells(first)]
        if not {"G", "E", "P"}.issubset(set(head)):
            continue
        name_i = next((i for i, h in enumerate(head) if _norm(h) in {"name", "nom", "nombre"}), 1)
        g_i, e_i, p_i = head.index("G"), head.index("E"), head.index("P")
        gp_i = head.index("GP") if "GP" in head else None
        team = home if side == 0 else away
        for tr in table.find_all("tr")[1:]:
            cells = _cells(tr)
            if len(cells) <= max(g_i, e_i, p_i, name_i):
                continue
            name = clean_text(cells[name_i])
            goals = _int(cells[g_i])
            if not name or goals is None or sum(ch.isalpha() for ch in name) < 2:
                continue
            cap = re.search(r"\d+", cells[0] or "")
            sheet["players"].append(dict(
                side=side, team_name=team, player_name=display_name(name),
                cap_number=int(cap.group(0)) if cap and name_i != 0 else None,
                goals=goals,
                penalty_goals=(_int(cells[gp_i]) or 0) if gp_i is not None and gp_i < len(cells) else 0,
                exclusions=_int(cells[e_i]) or 0,
                penalties_conceded=_int(cells[p_i]) or 0,
            ))
        side += 1
        if side >= 2:
            break
    return sheet


# ---------------------------------------------------------------- refresh
def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def fixture_status(home_score, away_score, start_text: str | None, now: datetime | None = None) -> str:
    if home_score is not None and away_score is not None:
        return "finished"
    now = now or datetime.now()
    if start_text:
        try:
            if datetime.strptime(start_text[:16], "%Y-%m-%d %H:%M") < now:
                return "result_pending"
        except ValueError:
            pass
    return "scheduled"


def _default_fetch() -> Callable[[str], str]:
    import httpx

    client = httpx.Client(timeout=REQUEST_TIMEOUT, follow_redirects=True,
                          headers={"User-Agent": USER_AGENT, "Accept-Language": "en,fr;q=0.8"})

    def fetch(url: str) -> str:
        """Polite fetch: one retry with a pause on 429/5xx, then the same page without /en/."""
        variants = [url] + ([url.replace("/en/", "/", 1)] if "/en/" in url else [])
        last = None
        for variant in variants:
            for attempt in range(2):
                if POLITE_DELAY:
                    time.sleep(POLITE_DELAY * (1 + 4 * attempt))
                response = client.get(variant)
                if response.status_code == 200:
                    return response.text
                last = RuntimeError(f"HTTP {response.status_code}")
                if response.status_code not in (429, 500, 502, 503, 504):
                    break
        raise last or RuntimeError("page vide")

    fetch.close = client.close  # type: ignore[attr-defined]
    return fetch


def _refresh_from_html(db: Session, source, fetch: Callable[[str], str] | None = None, now: datetime | None = None,
                       spec: tuple[int, str, str] | None = None, api_mode: bool = False) -> int:
    """HTML reader. In ``api_mode`` the calendar/standings already came from the API:
    only scorers (summary page) and a few match sheets are read, stopping at the first refusal."""
    from models import OfficialFixture, OfficialStanding, OfficialTeamStat
    from ffn_models import OfficialMatchDetail, OfficialPlayerMatchStat
    from scorer_models import OfficialScorerStanding

    spec = spec or tournament_for_url(source.url)
    if not spec:
        raise ValueError(f"Tournoi FFN inconnu pour {source.url}")
    tid, competition, season = spec
    own_fetch = fetch is None
    fetch = fetch or _default_fetch()
    now = now or datetime.now()
    errors: list[str] = []
    count = 0
    try:
        refused = {"flag": False}

        def get(url: str) -> str | None:
            if refused["flag"] and api_mode:
                return None
            try:
                return fetch(url)
            except Exception as exc:  # one bad page must not stop the run
                errors.append(f"{url.rsplit('/tournament/', 1)[-1]}: {str(exc)[:80]}")
                if "429" in str(exc):
                    refused["flag"] = True
                return None

        summary = get(f"{BASE}/en/tournament/{tid}/summary") or ""
        ranking = "" if api_mode else (get(f"{BASE}/en/tournament/{tid}/ranking") or "")
        if not summary and not ranking and not api_mode:
            raise RuntimeError("; ".join(errors) or "FFN injoignable")
        if api_mode:
            fixtures = {}
            for f in db.scalars(select(OfficialFixture).where(OfficialFixture.source_id == source.id)).all():
                if f.external_key.startswith("ffn-wp-") and f.status == "finished":
                    fixtures[int(f.external_key[7:])] = dict(match_id=int(f.external_key[7:]), start_text=f.start_text,
                                                             home_score=f.home_score, away_score=f.away_score,
                                                             home_team=f.home_team, away_team=f.away_team)
            match_ids, calendars, ranking = set(), set(), ""

        else:
            fixtures = parse_fixture_rows(summary, tid)
            match_ids, calendars = discover_links(summary, tid)
        more_ids, more_cal = discover_links(ranking, tid)
        match_ids |= more_ids
        calendars |= more_cal
        seen_cal: set[str] = set()
        queue = sorted(calendars)
        while queue and len(seen_cal) < MAX_CALENDAR_PAGES:
            url = queue.pop(0)
            if url in seen_cal:
                continue
            seen_cal.add(url)
            html = get(url)
            if not html:
                continue
            for mid, item in parse_fixture_rows(html, tid).items():
                fixtures.setdefault(mid, {}).update({k: v for k, v in item.items() if v is not None})
            ids, cals = discover_links(html, tid)
            match_ids |= ids
            queue.extend(sorted(c for c in cals if c not in seen_cal))
        for mid in match_ids:
            fixtures.setdefault(mid, {"match_id": mid})

        # ---- standings
        standings = parse_standings(ranking)
        if standings:
            db.execute(delete(OfficialStanding).where(OfficialStanding.source_id == source.id))
            for row in standings:
                db.add(OfficialStanding(source_id=source.id, competition=competition, season=season,
                                        category="Women", source_url=f"{BASE}/en/tournament/{tid}/ranking", **row))
            count += len(standings)

        # ---- match sheets for played or past matches
        existing = {f.external_key: f for f in db.scalars(select(OfficialFixture).where(OfficialFixture.source_id == source.id)).all()}
        have_players = {k for (k,) in db.execute(select(OfficialPlayerMatchStat.external_key).where(OfficialPlayerMatchStat.competition == competition, OfficialPlayerMatchStat.season == season)).all()}
        sheets_read = 0
        def due(mid: int) -> bool:
            key = f"ffn-wp-{mid}"
            item = fixtures.get(mid, {})
            start = item.get("start_text") or (existing[key].start_text if key in existing else None)
            if key in have_players and key in existing and existing[key].status == "finished":
                return False
            if item.get("home_score") is not None:
                return True
            if not start:
                return True  # unknown date: the sheet tells us
            try:
                return datetime.strptime(start[:16], "%Y-%m-%d %H:%M") <= now
            except ValueError:
                return True
        sheet_cap = SHEETS_PER_API_RUN if api_mode else MAX_SHEETS_PER_RUN
        for mid in sorted(fixtures, key=lambda m: fixtures[m].get("start_text") or "0000"):
            if refused["flag"] or sheets_read >= sheet_cap or not due(mid):
                continue
            url = f"{BASE}/en/tournament/{tid}/match/{mid}/results"
            html = get(url)
            sheets_read += 1
            if not html:
                continue
            sheet = parse_match_sheet(html)
            item = fixtures.setdefault(mid, {"match_id": mid})
            for k in ("home_team", "away_team", "start_text", "home_score", "away_score"):
                if sheet.get(k) not in (None, ""):
                    item[k] = sheet[k]
            key = f"ffn-wp-{mid}"
            if sheet.get("home_periods") and len(sheet["home_periods"]) == 4:
                detail = db.scalar(select(OfficialMatchDetail).where(OfficialMatchDetail.external_key == key)) or OfficialMatchDetail(external_key=key)
                detail.home_periods = "-".join(map(str, sheet["home_periods"]))
                detail.away_periods = "-".join(map(str, sheet["away_periods"]))
                detail.shootout = sheet.get("shootout", "")
                detail.referees = sheet.get("referees", "")
                detail.source_url = url
                detail.updated_at = _utcnow()
                db.add(detail)
            if sheet["players"] and item.get("home_score") is not None:
                db.execute(delete(OfficialPlayerMatchStat).where(OfficialPlayerMatchStat.external_key == key))
                seen_players = set()
                for p in sheet["players"]:
                    team = p["team_name"] or (item.get("home_team") if p["side"] == 0 else item.get("away_team")) or ""
                    ident = (team, p["player_name"])
                    if ident in seen_players:
                        continue
                    seen_players.add(ident)
                    db.add(OfficialPlayerMatchStat(
                        external_key=key, competition=competition, season=season, team_name=team,
                        player_name=p["player_name"], cap_number=p["cap_number"], goals=p["goals"],
                        penalty_goals=p["penalty_goals"], exclusions=p["exclusions"],
                        penalties_conceded=p["penalties_conceded"]))
                count += len(seen_players)

        # ---- fixtures upsert (the API already did it in api_mode)
        for mid, item in ({} if api_mode else fixtures).items():
            key = f"ffn-wp-{mid}"
            row = existing.get(key)
            if not row:
                if not (item.get("home_team") and item.get("away_team")):
                    continue
                row = OfficialFixture(source_id=source.id, external_key=key, competition=competition,
                                      season=season, category="Women")
                db.add(row)
            row.home_team = item.get("home_team") or row.home_team
            row.away_team = item.get("away_team") or row.away_team
            row.start_text = item.get("start_text") or row.start_text or ""
            if item.get("home_score") is not None and item.get("away_score") is not None:
                row.home_score, row.away_score = item["home_score"], item["away_score"]
            row.status = fixture_status(row.home_score, row.away_score, row.start_text, now)
            row.venue = row.home_team
            row.source_url = f"{BASE}/en/tournament/{tid}/match/{mid}/results"
            row.updated_at = _utcnow()
            count += 1
        db.flush()

        # ---- placeholders seeded before the feed existed are superseded
        if competition == "Elite Féminine" and any(k.startswith("ffn-wp-") for k in [f"ffn-wp-{m}" for m in fixtures]):
            db.execute(delete(OfficialFixture).where(OfficialFixture.external_key.like("ffn-elitef-2627-granville-%")))

        # ---- scorers + team stats from the match sheets (fallback: summary top lists)
        lines = db.scalars(select(OfficialPlayerMatchStat).where(OfficialPlayerMatchStat.competition == competition, OfficialPlayerMatchStat.season == season)).all()
        scorer_rows: list[dict] = []
        if lines:
            agg: dict[tuple[str, str], dict] = {}
            team_agg: dict[str, dict] = defaultdict(lambda: dict(G=0, GP=0, EX20=0, PE=0))
            for line in lines:
                a = agg.setdefault((line.player_name, line.team_name), dict(goals=0, pens=0, matches=0))
                a["goals"] += line.goals
                a["pens"] += line.penalty_goals
                a["matches"] += 1
                t = team_agg[line.team_name]
                t["G"] += line.goals
                t["GP"] += line.penalty_goals
                t["EX20"] += line.exclusions
                t["PE"] += line.penalties_conceded
            for (player, team), a in agg.items():
                if a["goals"] <= 0:
                    continue
                scorer_rows.append(dict(player_name=player, team_name=team, goals=a["goals"],
                                        matches_played=a["matches"], penalties=a["pens"],
                                        non_penalty_goals=a["goals"] - a["pens"],
                                        goals_per_match=round(a["goals"] / a["matches"], 2) if a["matches"] else None,
                                        coverage_label="official_match_sheets"))
            db.execute(delete(OfficialTeamStat).where(OfficialTeamStat.source_id == source.id))
            for team, metrics in team_agg.items():
                for metric, value in metrics.items():
                    db.add(OfficialTeamStat(source_id=source.id, competition=competition, season=season,
                                            category="Women", team_name=team, metric=metric, value=value,
                                            source_url=f"{BASE}/en/tournament/{tid}/summary"))
        else:
            tables = parse_scorer_tables(summary)
            if tables:
                pens = {(r["player_name"], r["team_name"]): r["value"] for r in (tables[1] if len(tables) > 1 else [])}
                for r in tables[0]:
                    p = pens.get((r["player_name"], r["team_name"]))
                    scorer_rows.append(dict(player_name=r["player_name"], team_name=r["team_name"], goals=r["value"],
                                            matches_played=None, penalties=p,
                                            non_penalty_goals=(r["value"] - p) if p is not None else None,
                                            goals_per_match=None, coverage_label="official_top_list"))
        full_ranking = db.scalar(select(OfficialScorerStanding.id).where(
            OfficialScorerStanding.competition == competition, OfficialScorerStanding.season == season,
            OfficialScorerStanding.coverage_label == "official_full_ranking").limit(1)) is not None
        if scorer_rows and not full_ranking:
            scorer_rows.sort(key=lambda r: (-r["goals"], _norm(r["player_name"])))
            db.execute(delete(OfficialScorerStanding).where(OfficialScorerStanding.competition == competition,
                                                            OfficialScorerStanding.season == season))
            db.flush()
            position = 0
            last = None
            for index, r in enumerate(scorer_rows, start=1):
                if r["goals"] != last:
                    position, last = index, r["goals"]
                db.add(OfficialScorerStanding(source_id=source.id, competition=competition, season=season,
                                              category="Women", country="France",
                                              level="N1" if "nationale" in competition.lower() else "Elite",
                                              position=position, source_url=f"{BASE}/en/tournament/{tid}/summary",
                                              source_quality="official", **r))
            count += len(scorer_rows)
        db.commit()
        try:
            sync_rosters_from_sheets(db, competition, season)
        except Exception as exc:
            db.rollback()
            errors.append(f"effectifs: {str(exc)[:80]}")
    finally:
        if own_fetch and hasattr(fetch, "close"):
            fetch.close()  # type: ignore[attr-defined]
    source.last_error = ("Pages partielles : " + " | ".join(errors[:3]))[:1000] if errors else ""
    return count


def apply_snapshot(db: Session, source, snap: dict, now: datetime | None = None) -> int:
    """Write an API snapshot (calendar, scores, standings) for one tournament."""
    from models import OfficialFixture, OfficialStanding

    now = now or datetime.now()
    competition, season = snap.get("competition") or "", snap.get("season") or ""
    count = 0
    existing = {f.external_key: f for f in db.scalars(select(OfficialFixture).where(OfficialFixture.source_id == source.id)).all()}
    tid = snap["tournament"]["id"]
    for m in snap.get("matches", []):
        key = f"ffn-wp-{m['id']}"
        row = existing.get(key) or db.scalar(select(OfficialFixture).where(OfficialFixture.external_key == key))
        if not row:
            row = OfficialFixture(source_id=source.id, external_key=key, competition=competition, season=season, category="Women")
            db.add(row)
        row.source_id, row.competition, row.season, row.category = source.id, competition, season, "Women"
        row.home_team, row.away_team = team_label(m.get("home", "")), team_label(m.get("away", ""))
        row.start_text = m.get("start") or ""
        row.home_score, row.away_score = m.get("home_score"), m.get("away_score")
        if m.get("canceled"):
            row.status = "cancelled"
        elif m.get("postponed"):
            row.status = "postponed"
        else:
            row.status = fixture_status(row.home_score, row.away_score, row.start_text, now)
        group = m.get("group") or ""
        row.venue = f"{group} · {m.get('round')}" if m.get("round") else group
        row.source_url = f"{BASE}/en/tournament/{tid}/match/{m['id']}/results"
        row.updated_at = _utcnow()
        count += 1
    standings = snap.get("standings") or {}
    if standings:
        db.execute(delete(OfficialStanding).where(OfficialStanding.source_id == source.id))
        several = len(standings) > 1
        for group, rows in standings.items():
            for r in rows:
                if r.get("position") is None:
                    continue
                db.add(OfficialStanding(
                    source_id=source.id, competition=f"{competition} · {group}" if several else competition,
                    season=season, category="Women", position=r["position"], team_name=team_label(r.get("team_name", "")),
                    points=r.get("points") or 0, played=r.get("played") or 0, won=r.get("won") or 0, lost=r.get("lost") or 0,
                    goals_for=r.get("goals_for") or 0, goals_against=r.get("goals_against") or 0,
                    goal_diff=r.get("goal_diff") or 0, source_url=f"{BASE}/en/tournament/{tid}/ranking"))
                count += 1
    if snap.get("matches") and competition and season:
        # Hand-entered rows for the same championship are superseded by the official feed.
        db.execute(delete(OfficialFixture).where(OfficialFixture.competition == competition, OfficialFixture.season == season,
                                                 ~OfficialFixture.external_key.like("ffn-wp-%")))
    db.commit()
    return count


def refresh_ffn_source(db: Session, source, fetch: Callable[[str], str] | None = None, now: datetime | None = None,
                       api=None) -> int:
    """Refresh one FFN tournament: Leverade API first (complete calendar, scores, standings),
    then a light HTML pass for scorers and a few match sheets. Falls back to HTML only."""
    from services import leverade_api

    m = re.search(r"/tournament/(\d+)", source.url or "")
    if not m:
        raise ValueError(f"Tournoi FFN inconnu pour {source.url}")
    tid = int(m.group(1))
    own_api = api is None and fetch is None
    get_json = api or (leverade_api.default_get_json() if fetch is None else None)
    api_error = ""
    snap = None
    try:
        if get_json:
            snap = leverade_api.build_snapshot(get_json, tid)
    except Exception as exc:
        api_error = f"API Leverade : {str(exc)[:120]}"
    finally:
        if own_api and get_json is not None and hasattr(get_json, "close"):
            get_json.close()
    if snap and snap.get("matches"):
        count = apply_snapshot(db, source, snap, now)
        if snap["tournament"].get("status") == "finished" or os.getenv("FFN_HTML_ENRICH", "1") != "1":
            source.last_error = ""
            return count
        try:
            count += _refresh_from_html(db, source, fetch=fetch, now=now,
                                        spec=(tid, snap["competition"], snap["season"]), api_mode=True)
            if source.last_error:
                source.last_error = ("Calendrier, scores et classement : API OK. Buteuses / feuilles : " + source.last_error)[:1000]
        except Exception as exc:
            db.rollback()
            source.last_error = f"Calendrier, scores et classement : API OK. Buteuses : {str(exc)[:200]}"
        return count
    spec = tournament_for_url(source.url)
    if not spec:
        raise RuntimeError(api_error or "Tournoi FFN sans données")
    count = _refresh_from_html(db, source, fetch=fetch, now=now, spec=spec)
    if api_error:
        source.last_error = (api_error + " | " + (source.last_error or ""))[:1000]
    return count


ARCHIVE_DIR = Path(__file__).resolve().parents[1] / "data" / "ffn_archive"


def source_name(competition: str, season: str) -> str:
    return f"FFN — {competition} {season} (résultats officiels)"


def load_archives(db: Session) -> int:
    """Finished championships are stored in the repository (data/ffn_archive/*.json):
    they survive every restart and never depend on the federation site again."""
    import json
    from models import OfficialDataSource

    loaded = 0
    if not ARCHIVE_DIR.exists():
        return 0
    for path in sorted(ARCHIVE_DIR.glob("*.json")):
        try:
            snap = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        tid = snap.get("tournament", {}).get("id")
        if not tid or not snap.get("matches"):
            continue
        url = f"{BASE}/en/tournament/{tid}/summary"
        source = db.scalar(select(OfficialDataSource).where(OfficialDataSource.url == url))
        finished = snap["tournament"].get("status") == "finished"
        if not source:
            source = OfficialDataSource(name=source_name(snap["competition"], snap["season"]), provider="FFN", region="France",
                                        url=url, parser_kind=PARSER_KIND, refresh_interval_hours=720 if finished else 3)
            db.add(source)
            db.flush()
        elif source.records_count:
            continue
        count = apply_snapshot(db, source, snap)
        source.records_count = count
        if finished:
            source.last_success_at = _utcnow()
            source.last_error = ""
        db.commit()
        loaded += 1
    return loaded


def discover_sources(db: Session, get_json=None) -> int:
    """Add every FFN women's Elite / N1 tournament found on the Leverade API."""
    from models import OfficialDataSource
    from services import leverade_api

    own = get_json is None
    get_json = get_json or leverade_api.default_get_json()
    added = 0
    try:
        for t in leverade_api.discover_women_tournaments(get_json):
            url = f"{BASE}/en/tournament/{t['id']}/summary"
            if db.scalar(select(OfficialDataSource).where(OfficialDataSource.url == url)):
                continue
            season = leverade_api.season_label([], t["name"], t["created_at"])
            name = source_name(t["competition"], season)
            if db.scalar(select(OfficialDataSource).where(OfficialDataSource.name == name)):
                name = f"{name[:150]} #{t['id']}"
            db.add(OfficialDataSource(name=name, provider="FFN", region="France", url=url, parser_kind=PARSER_KIND,
                                      refresh_interval_hours=720 if t["status"] == "finished" else 3))
            added += 1
        db.commit()
    finally:
        if own and hasattr(get_json, "close"):
            get_json.close()
    return added


def refresh_all_ffn(db: Session, force: bool = False) -> list:
    """Archives first (no network), then discovery + refresh of due FFN tournaments."""
    from models import OfficialDataSource
    from services.official_data import refresh_source, source_is_due

    for spec in source_specs():
        if not db.scalar(select(OfficialDataSource).where(OfficialDataSource.url == spec["url"])):
            db.add(OfficialDataSource(**spec))
    db.commit()
    try:
        load_archives(db)
    except Exception:
        db.rollback()
    try:
        discover_sources(db)
    except Exception:
        db.rollback()
    from services import extranat_wp
    spec = extranat_wp.source_spec()
    if not db.scalar(select(OfficialDataSource).where(OfficialDataSource.url == spec["url"])):
        db.add(OfficialDataSource(**spec))
        db.commit()
    runs = []
    kinds = [PARSER_KIND, extranat_wp.PARSER_KIND]
    for source in db.scalars(select(OfficialDataSource).where(OfficialDataSource.parser_kind.in_(kinds))).all():
        if force or source_is_due(source):
            runs.append(refresh_source(db, source))
    try:
        from services.official_fixture_evidence import promote_official_fixtures
        promote_official_fixtures(db)
    except Exception:
        db.rollback()
    return runs


# ---------------------------------------------------------------- rosters from match sheets
def display_name(raw: str) -> str:
    """'Veronika LAPINA' → 'Veronika Lapina' (FFN writes surnames in capitals)."""
    words = []
    for word in clean_text(raw).split(" "):
        if word.isupper() and len(word) > 1:
            word = "-".join(p[:1] + p[1:].lower() for p in word.split("-"))
        words.append(word)
    return " ".join(words)


def _name_key(raw: str) -> str:
    return " ".join(sorted(_norm(raw).split()))


def sync_rosters_from_sheets(db: Session, competition: str, season: str) -> dict:
    """Confirm each club's current roster from the official match sheets of the season.

    A player is "confirmed" only when she appears on at least one official sheet of
    the season. Earlier-season players never seen this season are flagged, not deleted.
    """
    from models import ScoutingPlayer, ScoutingTeam
    from ffn_models import OfficialPlayerMatchStat

    lines = db.scalars(select(OfficialPlayerMatchStat).where(
        OfficialPlayerMatchStat.competition == competition, OfficialPlayerMatchStat.season == season)).all()
    by_team: dict[str, dict[str, dict]] = defaultdict(dict)
    for line in lines:
        if not line.team_name:
            continue
        key = _name_key(line.player_name)
        p = by_team[line.team_name].setdefault(key, dict(name=line.player_name, caps=defaultdict(int), matches=0,
                                                         goals=0, pens=0, excl=0))
        p["matches"] += 1
        p["goals"] += line.goals
        p["pens"] += line.penalty_goals
        p["excl"] += line.exclusions
        if line.cap_number is not None:
            p["caps"][line.cap_number] += 1
    clubs = db.scalars(select(ScoutingTeam).where(ScoutingTeam.team_type == "club")).all()
    stats = dict(teams=0, confirmed=0, created=0, not_seen=0)
    level = "N1" if "nationale" in competition.lower() else "Élite"
    for team_name, players in by_team.items():
        team = next((t for t in clubs if (t.category or "Women") == "Women" and same_team(t.name, team_name)), None)
        if not team:
            team = ScoutingTeam(external_key=f"ffn-wp-team-{_norm(team_name).replace(' ', '-')}"[:250], name=team_name,
                                team_type="club", category="Women", country="France", competition=competition,
                                season_label=season, priority=50)
            db.add(team)
            db.flush()
            clubs.append(team)
        team.roster_status = "current_confirmed_official_sheets"
        team.season_label = season
        team.competition = team.competition or competition
        team.source_note = (f"Effectif {season} confirmé par les feuilles de match officielles FFN ({competition}). "
                            "Une joueuse n’y figure qu’après être apparue sur au moins une feuille de match.")
        stats["teams"] += 1
        existing = db.scalars(select(ScoutingPlayer).where(ScoutingPlayer.scouting_team_id == team.id)).all()
        index = {_name_key(p.name): p for p in existing}
        for key, info in players.items():
            row = index.get(key)
            if not row:
                row = ScoutingPlayer(scouting_team_id=team.id, name=display_name(info["name"]), role="Poste à confirmer")
                db.add(row)
                stats["created"] += 1
            cap = max(info["caps"].items(), key=lambda kv: kv[1])[0] if info["caps"] else row.cap_number
            row.cap_number = cap
            row.source_season = season
            row.source_quality = "official_match_sheet"
            row.current_status = "confirmed_current_season"
            if cap == 1 or cap == 13:
                row.role = row.role if row.role and "confirm" not in row.role.lower() else "Gardienne (bonnet n° %d)" % cap
            row.note = (f"{level} {season} · {info['matches']} feuille{'s' if info['matches'] > 1 else ''} de match · "
                        f"{info['goals']} but{'s' if info['goals'] > 1 else ''} (dont {info['pens']} sur penalty) · "
                        f"{info['excl']} exclusion{'s' if info['excl'] > 1 else ''}")
            stats["confirmed"] += 1
        for key, row in index.items():
            if key not in players and row.current_status != "confirmed_current_season":
                row.current_status = "not_seen_current_season"
                stats["not_seen"] += 1
    db.commit()
    return stats
