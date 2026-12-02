import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services import leverade_api as lv

T = {"data": {"type": "tournament", "id": "1340059", "attributes": {"gender": "female", "name": "Elite Féminine",
     "status": "in_progress", "created_at": "2026-07-06 09:46:36"}}}
GROUPS = {"data": [{"type": "group", "id": "3705505", "attributes": {"name": "Phase régulière", "type": "league", "order": 1}}]}
ROUNDS = {"data": [{"type": "round", "id": "19751405", "attributes": {"name": "Journée 1"}}]}
MATCHES = {"data": [
    {"type": "match", "id": "145313786", "attributes": {"datetime": "2026-11-14 17:00:00", "finished": True, "canceled": False, "postponed": False, "rest": False},
     "meta": {"home_team": "15891576", "away_team": "15891580"}, "relationships": {"round": {"data": {"type": "round", "id": "19751405"}}}},
    {"type": "match", "id": "145313789", "attributes": {"datetime": "2026-12-05 18:00:00", "finished": False, "canceled": False, "postponed": False, "rest": False},
     "meta": {"home_team": "15891575", "away_team": "15891578"}, "relationships": {"round": {"data": {"type": "round", "id": "19751405"}}}},
], "included": [
    {"type": "result", "id": "1", "attributes": {"value": 51}, "relationships": {"match": {"data": {"id": "145313786"}}, "team": {"data": {"id": "15891576"}}, "period": {"data": None}}},
    {"type": "result", "id": "2", "attributes": {"value": 4}, "relationships": {"match": {"data": {"id": "145313786"}}, "team": {"data": {"id": "15891580"}}, "period": {"data": None}}},
    {"type": "result", "id": "3", "attributes": {"value": 12}, "relationships": {"match": {"data": {"id": "145313786"}}, "team": {"data": {"id": "15891576"}}, "period": {"data": {"id": "9"}}}},
    {"type": "team", "id": "15891576", "attributes": {"name": "GRAND NANCY AQUATIQUE CLUB"}},
    {"type": "team", "id": "15891580", "attributes": {"name": "SPORTING CLUB  DES NAGEURS DE CHOISY LE ROI"}},
    {"type": "team", "id": "15891575", "attributes": {"name": "LILLE UC MÉTROPOLE WATER-POLO"}},
    {"type": "team", "id": "15891578", "attributes": {"name": "GRANVILLE WATERPOLO"}},
]}
STANDINGS = {"meta": {"standingsrows": [
    {"name": "CERCLE DES NAGEURS DE MARSEILLE", "position": 1, "standingsstats": [
        {"type": "score", "value": 27}, {"type": "played_matches", "value": 9}, {"type": "won_matches", "value": 9},
        {"type": "drawn_matches", "value": 0}, {"type": "lost_matches", "value": 0}, {"type": "value", "value": 280},
        {"type": "value_against", "value": 47}, {"type": "value_difference", "value": 233}]},
    {"name": "GRANVILLE WATERPOLO", "position": 6, "standingsstats": [
        {"type": "score", "value": 9}, {"type": "played_matches", "value": 7}, {"type": "won_matches", "value": 3},
        {"type": "lost_matches", "value": 4}, {"type": "value", "value": 88}, {"type": "value_against", "value": 114},
        {"type": "value_difference", "value": -26}]}]}}
LIST = {"data": [
    {"type": "tournament", "id": "1318172", "attributes": {"gender": "female", "name": "Nationale 1 Féminine", "status": "finished", "created_at": "2025-07-17 10:00:00"}},
    {"type": "tournament", "id": "1340061", "attributes": {"gender": "female", "name": "U16 Féminine", "status": "in_progress", "created_at": "2026-07-06 10:00:00"}},
    {"type": "tournament", "id": "1182460", "attributes": {"gender": "male", "name": "ELITE MASCULIN 2023", "status": "finished", "created_at": "2022-09-20 10:00:00"}},
    {"type": "tournament", "id": "1182461", "attributes": {"gender": "female", "name": "ELITE FEMININE 2023", "status": "finished", "created_at": "2022-09-20 10:00:00"}},
]}


def fake(path):
    if path.startswith("tournaments/1340059"):
        return T
    if path.startswith("tournaments?"):
        return LIST
    if path.startswith("groups?"):
        return GROUPS
    if path.startswith("rounds?"):
        return ROUNDS
    if path.startswith("matches?"):
        return MATCHES
    if path.endswith("/standings"):
        return STANDINGS
    raise RuntimeError(path)


def test_snapshot_scores_in_paris_time_and_standings():
    snap = lv.build_snapshot(fake, 1340059)
    assert snap["competition"] == "Elite Féminine" and snap["season"] == "2026-2027"
    played, upcoming = snap["matches"]
    assert (played["home_score"], played["away_score"]) == (51, 4)  # period line ignored
    assert played["start"] == "2026-11-14 18:00" and upcoming["start"] == "2026-12-05 19:00"
    assert upcoming["home_score"] is None and upcoming["round"] == "Journée 1"
    rows = snap["standings"]["Phase régulière"]
    assert rows[1]["team_name"] == "GRANVILLE WATERPOLO" and rows[1]["goal_diff"] == -26 and rows[1]["points"] == 9


def test_discovery_keeps_women_elite_and_n1_with_seasons():
    found = lv.discover_women_tournaments(fake)
    assert [(t["id"], t["competition"]) for t in found] == [(1318172, "Nationale 1 Féminine"), (1182461, "Elite Féminine")]
    assert lv.season_label([], "ELITE FEMININE 2023") == "2022-2023"
    assert lv.season_label([], "Nationale 1 Féminine", "2025-07-17 10:00:00") == "2025-2026"


def test_snapshot_and_archives_written_to_database():
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from db import Base
    import models  # noqa: F401
    import ffn_models  # noqa: F401
    import scorer_models  # noqa: F401
    from models import OfficialDataSource, OfficialFixture, OfficialStanding
    from services import ffn_waterpolo as ffn

    engine = create_engine(f"sqlite:///{Path(tempfile.mkdtemp()) / 'lv.db'}", future=True)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, future=True)()
    source = OfficialDataSource(**ffn.source_specs()[0])
    db.add(source)
    db.add(OfficialFixture(source_id=1, external_key="ffn-elitef-2627-granville-j1", competition="Elite Féminine",
                           season="2026-2027", start_text="2026-09-12 20:00", home_team="Lille", away_team="Granville"))
    db.commit()
    ffn.refresh_ffn_source(db, source, api=fake, fetch=lambda url: (_ for _ in ()).throw(RuntimeError("HTTP 429")),
                           now=datetime(2026, 12, 2, 12, 0))
    keys = {f.external_key: f for f in db.scalars(select(OfficialFixture)).all()}
    assert "ffn-elitef-2627-granville-j1" not in keys
    assert keys["ffn-wp-145313786"].status == "finished" and keys["ffn-wp-145313786"].home_team == "Grand Nancy Aquatique Club"
    assert keys["ffn-wp-145313789"].status == "scheduled" and keys["ffn-wp-145313789"].start_text == "2026-12-05 19:00"
    granville = db.scalar(select(OfficialStanding).where(OfficialStanding.team_name == "Granville Waterpolo"))
    assert granville.position == 6 and granville.season == "2026-2027"
    assert "API OK" in (source.last_error or "")

    loaded = ffn.load_archives(db)
    assert loaded >= 7
    n1 = db.scalars(select(OfficialStanding).where(OfficialStanding.competition == "Nationale 1 Féminine",
                                                   OfficialStanding.season == "2025-2026")).all()
    assert any(r.team_name == "Granville Waterpolo" and r.position == 2 for r in n1)
    assert ffn.load_archives(db) == 0  # idempotent: already loaded
