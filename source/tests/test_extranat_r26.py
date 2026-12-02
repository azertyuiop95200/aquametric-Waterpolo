import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services import extranat_wp as ex

FORM = """<select name="liste_championnat"><option data-libelle="1" value="">Choisir</option></select>
<div id="stockage"><option name="championnat" data-saison="2027" data-proprietaire="1725" value="1714">FF Natation - Elite Féminine</option>
<option name="championnat" data-saison="2027" data-proprietaire="1725" value="1713">FF Natation - Elite Masculine</option>
<option name="championnat" data-saison="2024" data-proprietaire="1725" value="1474">FF Natation - N1 Féminine</option>
<option name="championnat" data-saison="2027" data-proprietaire="1584" value="9">NORMANDIE - Régional Féminin</option></div>"""
TABLE = """<table class="classement"><tr><td>1.</td><td>BAKOC Verica (1999)</td><td>CAN</td><td>CERCLE DES NAGEURS DE MARSEILLE</td><td class="but">59</td></tr>
<tr><td>9.</td><td>KILIC-PEGOURIE Elhyne (2007)</td><td>FRA</td><td>LILLE UC MÉTROPOLE WATER-POLO</td><td class="but">24</td></tr>
<tr><td>10.</td><td>BEN MOUNA Sherihene (2008)</td><td>FRA</td><td>UNION ST-BRUNO BORDEAUX</td><td class="but">23</td></tr></table>"""


def test_championship_options_only_ffn_women():
    champs = ex.parse_championships(FORM)
    assert [(c["competition"], c["season"], c["value"]) for c in champs] == [
        ("Elite Féminine", "2026-2027", "1714"), ("Nationale 1 Féminine", "2023-2024", "1474")]


def test_scorer_table_names_years_and_clubs():
    rows = ex.parse_scorers(TABLE)
    assert rows[0] == dict(position=1, player_name="Verica Bakoc", birth_year=1999, nationality="CAN",
                           team_name="Cercle des Nageurs de Marseille", goals=59)
    assert rows[1]["player_name"] == "Elhyne Kilic-Pegourie"
    assert rows[2]["player_name"] == "Sherihene Ben Mouna" and rows[2]["team_name"] == "Union St-Bruno Bordeaux"


def test_archive_holds_full_rankings_for_past_and_current_seasons():
    import json
    data = json.loads(ex.ARCHIVE_FILE.read_text(encoding="utf-8"))["rankings"]
    assert len(data["Elite Féminine|2026-2027"]) > 50
    assert data["Nationale 1 Féminine|2025-2026"][0]["team_name"] == "Granville Waterpolo"
    assert {"Elite Féminine|2023-2024", "Nationale 1 Féminine|2024-2025"} <= set(data)


def test_archive_is_written_to_scorer_table():
    import tempfile
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from db import Base
    import models  # noqa: F401
    import ffn_models  # noqa: F401
    import scorer_models  # noqa: F401
    from models import OfficialDataSource
    from scorer_models import OfficialScorerStanding

    engine = create_engine(f"sqlite:///{Path(tempfile.mkdtemp()) / 'ex.db'}", future=True)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, future=True)()
    source = OfficialDataSource(**ex.source_spec())
    db.add(source)
    db.commit()
    assert ex.load_archive(db, source) > 500
    granville = db.scalars(select(OfficialScorerStanding).where(OfficialScorerStanding.season == "2025-2026",
                                                                OfficialScorerStanding.competition == "Nationale 1 Féminine")
                           .order_by(OfficialScorerStanding.position)).first()
    assert granville.team_name == "Granville Waterpolo" and granville.coverage_label == "official_full_ranking"
    assert ex.load_archive(db, source) == 0
    n = ex.enrich_rosters(db, {"Elite Féminine|2026-2027": ex.parse_scorers(TABLE)}, "2026-2027")
    assert n == 3
