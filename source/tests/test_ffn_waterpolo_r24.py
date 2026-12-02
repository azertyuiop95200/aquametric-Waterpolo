import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from services import ffn_waterpolo as ffn

RANKING = """<html><body><h2>Standings of Elite Féminine, Phase régulière</h2>
<table><tr><th>A/D</th><th>P</th><th>Name</th><th>P</th><th>PM</th><th>WM</th><th>LM</th><th>F</th><th>A</th><th>D</th></tr>
<tr><td><a href="/en/tournament/1340059/team/1">Look</a></td><td>1</td><td><img alt="CNM"> CERCLE DES NAGEURS DE MARSEILLE</td><td>27</td><td>9</td><td>9</td><td>0</td><td>280</td><td>47</td><td>233</td></tr>
<tr><td><a href="#">Look</a></td><td>6</td><td>GRANVILLE  WATERPOLO</td><td>9</td><td>7</td><td>3</td><td>4</td><td>88</td><td>114</td><td>-26</td></tr>
<tr><td><a href="#">Look</a></td><td>10</td><td>SPORTING CLUB DES NAGEURS DE CHOISY LE ROI</td><td>0</td><td>8</td><td>0</td><td>8</td><td>43</td><td>210</td><td>-167</td></tr>
</table><a href="/en/tournament/1340059/calendar/3705505">Calendar</a></body></html>"""

SUMMARY = """<html><body>
<table><tr><th>Team</th><th>Video</th><th>Date</th><th>Periods</th><th>Result</th></tr>
<tr><td><a href="/en/tournament/1340059/match/145313789/results">Look</a><img alt=""><img alt="">
 <span>Lille UC Métropole Water-Polo</span><span>Granville Waterpolo</span></td><td></td>
 <td>Sat, 12/05/2026 19:00 GMT+1</td><td><span>‐</span><span>‐</span></td><td>Sat, 12/05/2026 19:00 GMT+1</td></tr>
<tr><td><a href="/en/tournament/1340059/match/145313700/results">Look</a>
 <span>Granville Waterpolo</span><span>Sporting Club des Nageurs de Choisy le Roi</span></td><td></td>
 <td>Sat, 11/21/2026 20:00 GMT+1</td><td><span>4</span><span>2</span></td><td>22 - 11</td></tr>
</table>
<h3>Goals</h3><table><tr><th>Name</th><th>Team</th><th>Value</th></tr>
<tr><td>Verica Bakoc</td><td>Cercle des Nageurs de Marseille</td><td>51</td></tr>
<tr><td>Veronika Lapina</td><td>Granville Waterpolo</td><td>20</td></tr></table>
<h3>Goals penalty</h3><table><tr><th>Name</th><th>Team</th><th>Value</th></tr>
<tr><td>Verica Bakoc</td><td>Cercle des Nageurs de Marseille</td><td>8</td></tr></table>
</body></html>"""

SHEET = """<html><head><title>GRANVILLE WATERPOLO — SPORTING CLUB DES NAGEURS DE CHOISY LE ROI</title></head><body>
<h1>GRANVILLE WATERPOLO — SPORTING CLUB DES NAGEURS DE CHOISY LE ROI</h1>
<div>Information Time 20:00 GMT+1 Date Sat, 11/21/2026 Referees Jean DUPONT, Anne MARTIN Periods</div>
<table><tr><td>GRA</td><td>4</td><td>8</td><td>6</td><td>4</td><td>‐</td></tr>
<tr><td>SPO</td><td>2</td><td>2</td><td>3</td><td>4</td><td>‐</td></tr></table>
<h2>GRANVILLE WATERPOLO</h2>
<table><tr><th>Number</th><th>Name</th><th>G</th><th>GS</th><th>GE</th><th>GP</th><th>E</th><th>P</th></tr>
<tr><td><a href="#">Look</a> 1</td><td>Maëlle HEQUINMaëlle HEQUIN</td><td>0</td><td>0</td><td>0</td><td>0</td><td>0</td><td>0</td></tr>
<tr><td><a href="#">Look</a> 7</td><td>Veronika LAPINA</td><td>6</td><td>1</td><td>4</td><td>1</td><td>1</td><td>0</td></tr>
<tr><td><a href="#">Look</a> 9</td><td>Morgane LE BERRE</td><td>3</td><td>1</td><td>2</td><td>0</td><td>2</td><td>1</td></tr></table>
<h2>SPORTING CLUB DES NAGEURS DE CHOISY LE ROI</h2>
<table><tr><th>Number</th><th>Name</th><th>G</th><th>GS</th><th>GE</th><th>GP</th><th>E</th><th>P</th></tr>
<tr><td>Look 4</td><td>Alice MARTIN</td><td>5</td><td>0</td><td>5</td><td>0</td><td>3</td><td>0</td></tr></table>
</body></html>"""


def test_standings_parse_handles_link_column_and_uppercase_names():
    rows = ffn.parse_standings(RANKING)
    assert [r["position"] for r in rows] == [1, 6, 10]
    assert rows[1]["team_name"] == "Granville Waterpolo"
    assert rows[1] == dict(position=6, team_name="Granville Waterpolo", points=9, played=7, won=3, lost=4,
                           goals_for=88, goals_against=114, goal_diff=-26)
    assert rows[2]["goal_diff"] == -167


def test_us_dates_and_fixture_rows():
    assert ffn.parse_us_date("Sat, 12/05/2026 19:00 GMT+1") == "2026-12-05 19:00"
    rows = ffn.parse_fixture_rows(SUMMARY, 1340059)
    lille = rows[145313789]
    assert lille["home_team"].startswith("Lille") and lille["away_team"] == "Granville Waterpolo"
    assert lille["start_text"] == "2026-12-05 19:00" and lille["home_score"] is None
    choisy = rows[145313700]
    assert (choisy["home_score"], choisy["away_score"]) == (22, 11)


def test_scorer_tables_and_links():
    tables = ffn.parse_scorer_tables(SUMMARY)
    assert tables[0][0] == dict(player_name="Verica Bakoc", team_name="Cercle des Nageurs de Marseille", value=51)
    assert tables[1][0]["value"] == 8
    ids, cals = ffn.discover_links(RANKING + SUMMARY, 1340059)
    assert 145313789 in ids and any(c.endswith("/calendar/3705505") for c in cals)


def test_match_sheet_periods_players_and_duplicate_names():
    sheet = ffn.parse_match_sheet(SHEET)
    assert sheet["home_team"] == "Granville Waterpolo"
    assert sheet["start_text"] == "2026-11-21 20:00"
    assert sheet["home_periods"] == [4, 8, 6, 4] and sheet["home_score"] == 22 and sheet["away_score"] == 11
    names = [p["player_name"] for p in sheet["players"]]
    assert "Maëlle Hequin" in names
    lapina = next(p for p in sheet["players"] if p["player_name"] == "Veronika Lapina")
    assert lapina["goals"] == 6 and lapina["penalty_goals"] == 1 and lapina["exclusions"] == 1 and lapina["cap_number"] == 7
    assert sheet["players"][-1]["side"] == 1
    assert "Jean DUPONT" in sheet["referees"]


def test_status_marks_past_matches_without_score():
    now = datetime(2026, 12, 1, 23, 0)
    assert ffn.fixture_status(None, None, "2026-11-28 20:00", now) == "result_pending"
    assert ffn.fixture_status(None, None, "2026-12-05 19:00", now) == "scheduled"
    assert ffn.fixture_status(22, 11, "2026-11-21 20:00", now) == "finished"


def test_refresh_writes_standings_fixtures_scorers_and_replaces_placeholders():
    from db import Base
    import models  # noqa: F401
    import ffn_models  # noqa: F401
    import scorer_models  # noqa: F401
    from models import OfficialDataSource, OfficialFixture, OfficialStanding, OfficialTeamStat
    from scorer_models import OfficialScorerStanding

    path = Path(tempfile.mkdtemp()) / "ffn.db"
    engine = create_engine(f"sqlite:///{path}", future=True)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, future=True)()
    spec = ffn.source_specs()[0]
    source = OfficialDataSource(**spec)
    db.add(source)
    db.add(OfficialFixture(source_id=1, external_key="ffn-elitef-2627-granville-j1", competition="Elite Féminine",
                           season="2026-2027", start_text="2026-09-12 20:00", home_team="Lille", away_team="Granville Waterpolo"))
    db.commit()
    pages = {
        "summary": SUMMARY, "ranking": RANKING, "calendar/3705505": "<html></html>",
        "match/145313700/results": SHEET,
    }

    def fake_fetch(url):
        for key, html in pages.items():
            if url.endswith(key):
                return html
        raise RuntimeError("404")

    count = ffn.refresh_ffn_source(db, source, fetch=fake_fetch, now=datetime(2026, 12, 1, 23, 0))
    assert count > 0
    standings = db.scalars(select(OfficialStanding)).all()
    assert len(standings) == 3 and standings[0].competition == "Elite Féminine"
    fixtures = {f.external_key: f for f in db.scalars(select(OfficialFixture)).all()}
    assert "ffn-elitef-2627-granville-j1" not in fixtures
    played = fixtures["ffn-wp-145313700"]
    assert (played.home_score, played.away_score, played.status) == (22, 11, "finished")
    assert fixtures["ffn-wp-145313789"].status == "scheduled"
    scorers = db.scalars(select(OfficialScorerStanding).order_by(OfficialScorerStanding.position)).all()
    assert scorers[0].player_name == "Veronika Lapina" and scorers[0].goals == 6 and scorers[0].penalties == 1
    metrics = {(t.team_name, t.metric): t.value for t in db.scalars(select(OfficialTeamStat)).all()}
    assert metrics[("Granville Waterpolo", "G")] == 9
    assert metrics[("Granville Waterpolo", "EX20")] == 3


def test_rosters_are_confirmed_from_match_sheets():
    from db import Base
    import models  # noqa: F401
    import ffn_models  # noqa: F401
    import scorer_models  # noqa: F401
    from models import OfficialDataSource, ScoutingTeam, ScoutingPlayer

    path = Path(tempfile.mkdtemp()) / "roster.db"
    engine = create_engine(f"sqlite:///{path}", future=True)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, future=True)()
    old = ScoutingTeam(external_key="club-fr-granville-w-elite", name="Granville Water Polo", category="Women")
    db.add(old)
    db.flush()
    db.add(ScoutingPlayer(scouting_team_id=old.id, name="Veronika Lapina", cap_number=3, current_status="historical"))
    db.add(ScoutingPlayer(scouting_team_id=old.id, name="Ancienne Joueuse", current_status="historical"))
    source = OfficialDataSource(**ffn.source_specs()[0])
    db.add(source)
    db.commit()
    pages = {"summary": SUMMARY, "ranking": RANKING, "match/145313700/results": SHEET}

    def fake_fetch(url):
        for key, html in pages.items():
            if url.endswith(key):
                return html
        raise RuntimeError("404")

    ffn.refresh_ffn_source(db, source, fetch=fake_fetch, now=datetime(2026, 12, 1, 23, 0))
    players = {p.name: p for p in db.scalars(select(ScoutingPlayer).where(ScoutingPlayer.scouting_team_id == old.id)).all()}
    assert players["Veronika Lapina"].current_status == "confirmed_current_season"
    assert players["Veronika Lapina"].cap_number == 7 and "6 buts" in players["Veronika Lapina"].note
    assert players["Morgane Le Berre"].current_status == "confirmed_current_season"
    assert players["Ancienne Joueuse"].current_status == "not_seen_current_season"
    choisy = db.scalar(select(ScoutingTeam).where(ScoutingTeam.name.like("Sporting%")))
    assert choisy is not None and choisy.roster_status == "current_confirmed_official_sheets"
    assert ffn.display_name("Morgane LE BERRE") == "Morgane Le Berre"


def test_link_words_removed_and_div_standings_fallback():
    html = """<table><tr><th>Name</th><th>Team</th><th>Value</th></tr>
    <tr><td><a>Look</a> Verica BAKOC</td><td>Cercle des Nageurs de Marseille</td><td>51</td></tr></table>"""
    assert ffn.parse_scorer_tables(html)[0][0]["player_name"] == "Verica Bakoc"
    divs = """<div class="rank"><div>1</div><div>CERCLE DES NAGEURS DE MARSEILLE</div><div>27</div><div>9</div><div>9</div><div>0</div><div>280</div><div>47</div><div>233</div>
    <div>2</div><div>LILLE UC MÉTROPOLE WATER-POLO</div><div>18</div><div>6</div><div>6</div><div>0</div><div>120</div><div>42</div><div>78</div></div>"""
    rows = ffn.parse_standings(divs)
    assert [r["team_name"] for r in rows] == ["Cercle des Nageurs de Marseille", "Lille UC Métropole Water-Polo"]
    assert rows[1]["goal_diff"] == 78
