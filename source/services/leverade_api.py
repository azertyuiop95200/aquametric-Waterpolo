"""Public Leverade API (api.leverade.com) — the platform behind waterpolo.ffnatation.fr.

The public HTML site rate-limits automated readers (HTTP 429), but the JSON:API
used by the site answers anonymous reads for tournaments, groups, rounds, matches
(with final results and teams) and league standings. Player-level data
(participants, profiles) requires an authenticated account and is not used here.

All functions are pure over an injectable ``get_json`` so they can be tested
offline; ``default_get_json`` does polite HTTP calls.
"""
from __future__ import annotations

import os
import re
import time
from datetime import datetime, timezone
from typing import Callable
from zoneinfo import ZoneInfo

API = "https://api.leverade.com"
FFN_DELEGATION = "2517"
USER_AGENT = "Allenwise/1.0 (+water-polo statistics)"
PARIS = ZoneInfo("Europe/Paris")
DELAY = float(os.getenv("LEVERADE_DELAY", "0.3"))

GetJson = Callable[[str], dict]


def default_get_json() -> GetJson:
    import httpx

    client = httpx.Client(timeout=20, follow_redirects=True,
                          headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.api+json"})

    def get_json(path: str) -> dict:
        url = path if path.startswith("http") else f"{API}/{path.lstrip('/')}"
        for attempt in range(3):
            if DELAY:
                time.sleep(DELAY * (1 + 5 * attempt))
            response = client.get(url)
            if response.status_code == 200:
                return response.json()
            if response.status_code not in (429, 500, 502, 503, 504):
                break
        raise RuntimeError(f"Leverade HTTP {response.status_code} sur {url.split('?')[0].rsplit('/', 2)[-2:]}")

    get_json.close = client.close  # type: ignore[attr-defined]
    return get_json


def _pages(get_json: GetJson, path: str, size: int = 100, limit: int = 30) -> tuple[list, list]:
    data, included = [], []
    sep = "&" if "?" in path else "?"
    for number in range(1, limit + 1):
        page = get_json(f"{path}{sep}page[size]={size}&page[number]={number}")
        batch = page.get("data") or []
        data.extend(batch)
        included.extend(page.get("included") or [])
        if len(batch) < size:
            break
    return data, included


def competition_label(name: str) -> str | None:
    low = (name or "").lower()
    if "elite" in low or "élite" in low:
        return "Elite Féminine"
    if re.search(r"\b(n1|nationale 1)\b", low):
        return "Nationale 1 Féminine"
    if "coupe de la f" in low:
        return "Coupe de la Fédération Féminine"
    return None


def season_label(dates: list[str], fallback_name: str = "", created_at: str = "") -> str:
    """Season from the earliest match date (Aug→Jul), else from the name/creation year."""
    years = []
    for d in dates:
        try:
            dt = datetime.strptime(d[:10], "%Y-%m-%d")
        except (TypeError, ValueError):
            continue
        years.append(dt.year if dt.month >= 8 else dt.year - 1)
    if years:
        y = min(years)
        return f"{y}-{y + 1}"
    m = re.search(r"(20\d{2})", fallback_name or "")
    if m:
        y = int(m.group(1))
        return f"{y - 1}-{y}"
    if created_at:
        y = int(created_at[:4]) if int(created_at[5:7]) >= 6 else int(created_at[:4]) - 1
        return f"{y}-{y + 1}"
    return ""


def utc_to_paris(value: str | None) -> str | None:
    if not value:
        return None
    try:
        dt = datetime.strptime(value[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return dt.astimezone(PARIS).strftime("%Y-%m-%d %H:%M")


def discover_women_tournaments(get_json: GetJson) -> list[dict]:
    """Every FFN women's Elite / N1 / Coupe de la Fédération tournament since 2022."""
    data, _ = _pages(get_json, f"tournaments?filter=delegation.id:{FFN_DELEGATION}")
    out = []
    for t in data:
        a = t.get("attributes") or {}
        if a.get("gender") != "female":
            continue
        label = competition_label(a.get("name", ""))
        if not label:
            continue
        out.append(dict(id=int(t["id"]), name=a.get("name", ""), competition=label, status=a.get("status", ""),
                        created_at=a.get("created_at", "")))
    return out


STAT_MAP = {"score": "points", "played_matches": "played", "won_matches": "won", "drawn_matches": "drawn",
            "lost_matches": "lost", "value": "goals_for", "value_against": "goals_against",
            "value_difference": "goal_diff"}


def build_snapshot(get_json: GetJson, tournament_id: int) -> dict:
    t = get_json(f"tournaments/{tournament_id}")["data"]
    attrs = t.get("attributes") or {}
    groups, _ = _pages(get_json, f"groups?filter=tournament.id:{tournament_id}")
    snapshot = dict(tournament=dict(id=tournament_id, name=attrs.get("name", ""), gender=attrs.get("gender", ""),
                                    status=attrs.get("status", ""), created_at=attrs.get("created_at", "")),
                    groups=[], matches=[], standings={})
    for g in groups:
        ga = g.get("attributes") or {}
        gid = g["id"]
        snapshot["groups"].append(dict(id=int(gid), name=ga.get("name", ""), type=ga.get("type", ""), order=ga.get("order")))
        rounds, _ = _pages(get_json, f"rounds?filter=group.id:{gid}")
        round_names = {r["id"]: (r.get("attributes") or {}).get("name", "") for r in rounds}
        matches, included = _pages(get_json, f"matches?filter=round.group.id:{gid}&include=results,teams")
        teams = {i["id"]: (i.get("attributes") or {}).get("name", "") for i in included if i.get("type") == "team"}
        results = {}
        for i in included:
            if i.get("type") != "result":
                continue
            rel = i.get("relationships") or {}
            if (rel.get("period") or {}).get("data"):
                continue  # per-period lines: keep the match total only
            mid = ((rel.get("match") or {}).get("data") or {}).get("id")
            tid = ((rel.get("team") or {}).get("data") or {}).get("id")
            if mid and tid:
                results[(mid, tid)] = (i.get("attributes") or {}).get("value")
        for m in matches:
            ma = m.get("attributes") or {}
            meta = m.get("meta") or {}
            home, away = meta.get("home_team"), meta.get("away_team")
            if ma.get("rest") or not home or not away:
                continue
            hs, as_ = results.get((m["id"], home)), results.get((m["id"], away))
            round_id = (((m.get("relationships") or {}).get("round") or {}).get("data") or {}).get("id")
            snapshot["matches"].append(dict(
                id=int(m["id"]), group=ga.get("name", ""), group_type=ga.get("type", ""),
                round=round_names.get(round_id, ""), start=utc_to_paris(ma.get("datetime") or ma.get("date")),
                finished=bool(ma.get("finished")), canceled=bool(ma.get("canceled")), postponed=bool(ma.get("postponed")),
                home=teams.get(home, ""), away=teams.get(away, ""),
                home_score=hs if ma.get("finished") else None, away_score=as_ if ma.get("finished") else None))
        if ga.get("type") == "league":
            try:
                st = get_json(f"groups/{gid}/standings")
            except Exception:
                st = {}
            rows = []
            for row in ((st.get("meta") or {}).get("standingsrows") or []):
                stats = {s.get("type"): s.get("value") for s in row.get("standingsstats") or []}
                item = dict(position=row.get("position"), team_name=row.get("name", ""))
                for src, dst in STAT_MAP.items():
                    item[dst] = stats.get(src)
                rows.append(item)
            if rows:
                snapshot["standings"][ga.get("name", "")] = rows
    label = competition_label(snapshot["tournament"]["name"]) or snapshot["tournament"]["name"]
    snapshot["competition"] = label
    snapshot["season"] = season_label([m["start"] for m in snapshot["matches"] if m["start"]],
                                      snapshot["tournament"]["name"], snapshot["tournament"]["created_at"])
    snapshot["fetched_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return snapshot
