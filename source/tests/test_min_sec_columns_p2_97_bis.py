"""P2-97 bis : minutes et secondes dans deux colonnes (« Min » + « Sec », exports courants).

Avant : fichier entier refusé (« colonnes obligatoires absentes : chrono ») même quand l'utilisateur avait déclaré à
l'import le sens du temps (P2-357). Maintenant, avec ce sens DÉCLARÉ, les deux colonnes sont réunies en m:ss. Sans
déclaration, toujours refusé (restant ou écoulé : jamais deviné) ; valeur non entière ou secondes ≥ 60 : refusé, rien
n'est arrondi.
"""
from analytics.app_bridge import merge_csv_files

CSV = ("Period,Min,Sec,Team,Cap,Event,Outcome\n"
       "1,7,0,A,5,Shot,Goal\n"
       "1,6,12,B,3,Shot,Saved\n"
       "2,1,5,A,7,Shot,Goal\n")


def _times(rows):
    return sorted((r["periode"], r["chrono"]) for r in rows)


def test_undeclared_min_sec_still_refused_not_guessed():
    _, rows, errors, _ = merge_csv_files([("ms.csv", CSV.encode())])
    assert rows == []
    assert "chrono" in errors[0] and "deux colonnes" in errors[0] and "choisir à l'import" in errors[0]


def test_declared_remaining_clock_merges_min_and_sec():
    _, rows, errors, _ = merge_csv_files([("ms.csv", CSV.encode())], time_column="chrono")
    assert errors == []
    assert _times(rows) == [(1, 372.0), (1, 420.0), (2, 65.0)]


def test_declared_elapsed_min_sec_converted_to_remaining_clock():
    _, rows, errors, _ = merge_csv_files([("ms.csv", CSV.encode())], time_column="temps_ecoule")
    assert errors == []
    # période de 8 min : 7:00 écoulées = 1:00 restante ; 6:12 -> 1:48 ; 1:05 -> 6:55
    assert _times(rows) == [(1, 60.0), (1, 108.0), (2, 415.0)]


def test_min_sec_columns_not_listed_as_unread():
    _, rows, errors, _ = merge_csv_files([("ms.csv", CSV.encode())], time_column="chrono")
    assert errors == [] and len(rows) == 3
    assert not any("colonnes non lues" in e and ("Min" in e or "Sec" in e) for e in errors)


def test_non_integer_or_out_of_range_seconds_refused_not_rounded():
    for bad in ("1,6,72,B,3,Shot,Saved\n", "1,6,1.5,B,3,Shot,Saved\n", "1,six,12,B,3,Shot,Saved\n"):
        text = "Period,Min,Sec,Team,Cap,Event,Outcome\n1,7,0,A,5,Shot,Goal\n" + bad
        _, rows, errors, _ = merge_csv_files([("ms.csv", text.encode())], time_column="chrono")
        assert rows == []
        assert "rien n'est arrondi" in errors[0]


def test_explicit_clock_column_wins_over_min_sec():
    text = ("Period,Chrono,Min,Sec,Team,Cap,Event,Outcome\n"
            "1,7:00,3,0,A,5,Shot,Goal\n")
    _, rows, errors, _ = merge_csv_files([("ms.csv", text.encode())], time_column="temps_ecoule")
    assert _times(rows) == [(1, 420.0)]


def test_header_after_title_lines_found_with_declared_min_sec():
    text = "Feuille de match\nGranville - Nice\n" + CSV
    _, rows, errors, _ = merge_csv_files([("ms.csv", text.encode())], time_column="chrono")
    assert errors == []
    assert _times(rows) == [(1, 372.0), (1, 420.0), (2, 65.0)]


def test_excel_style_float_minutes_accepted():
    text = ("Period;Minutes;Seconds;Team;Cap;Event;Outcome\n"
            "1;7.0;0.0;A;5;Shot;Goal\n")
    _, rows, errors, _ = merge_csv_files([("ms.csv", text.encode())], time_column="chrono")
    assert errors == []
    assert _times(rows) == [(1, 420.0)]


# --- route + formulaires -------------------------------------------------------------------------------------------

def test_new_analysis_from_min_sec_stats_file_and_forms_mention_it():
    import os
    import uuid
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from db import SessionLocal
    from main import app
    from match_stats_models import MatchStatCoding
    from models import Match
    client = TestClient(app)
    r = client.post("/register", data={"name": "Coach", "email": f"p297b-{uuid.uuid4().hex[:10]}@example.com",
                                       "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303
    assert "« Min » + « Sec »" in client.get("/matches/new").text
    opponent = f"Adv {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": opponent,
                                               "colonne_temps": "chrono"},
                    files=[("files", ("ms.csv", CSV.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code in (200, 303), r.text
    with SessionLocal() as db:
        match = db.scalar(select(Match).where(Match.opponent == opponent))
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == match.id))
    assert coding is not None and coding.event_count == 3
