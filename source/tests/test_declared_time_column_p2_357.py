"""P2-357 : colonne de temps nommée seulement « Temps » / « Time » / « Tiempo »… (exports courants).

Avant : le fichier entier était refusé (« colonnes obligatoires absentes : chrono ») et il fallait renommer la colonne
dans un tableur. Le sens n'est toujours JAMAIS deviné (temps restant, écoulé ou de la vidéo), mais l'utilisateur peut
maintenant le DÉCLARER à l'import (sélecteur « colonne_temps »), comme l'équipe des fichiers sans colonne équipe (P2-326).
"""
import datetime as dt
import io
import os
import uuid

import pytest

from analytics.app_bridge import merge_csv_files, normalize_time_column

CSV = ("Period,Time,Team,Cap,Event,Outcome\n"
       "1,7:00,A,5,Shot,Goal\n"
       "1,6:12,B,3,Shot,Saved\n"
       "2,1:00,A,7,Shot,Goal\n")


def test_undeclared_time_column_is_still_refused_not_guessed():
    _, rows, errors, _ = merge_csv_files([("en.csv", CSV.encode())])
    assert rows == []
    assert "chrono" in errors[0] and "choisir à l'import le sens" in errors[0]


def test_declared_remaining_clock():
    _, rows, errors, _ = merge_csv_files([("en.csv", CSV.encode())], time_column="chrono")
    assert errors == []
    assert sorted((r["periode"], r["chrono"]) for r in rows) == [(1, 372.0), (1, 420.0), (2, 60.0)]


def test_declared_elapsed_time_is_converted_to_remaining_clock():
    _, rows, errors, _ = merge_csv_files([("en.csv", CSV.encode())], time_column="temps_ecoule")
    assert errors == []
    # période de 8 min : 7:00 écoulées = 1:00 restante ; 6:12 -> 1:48 ; 1:00 -> 7:00
    assert sorted((r["periode"], r["chrono"]) for r in rows) == [(1, 60.0), (1, 108.0), (2, 420.0)]


def test_declared_kind_never_overrides_an_explicit_clock_column():
    text = "Period,Clock,Time,Team,Event,Outcome\n1,7:00,0:12,A,Shot,Goal\n"
    _, rows, errors, _ = merge_csv_files([("x.csv", text.encode())], time_column="temps_ecoule")
    assert errors == [] and rows[0]["chrono"] == 420.0


def test_two_ambiguous_time_columns_stay_refused():
    text = "Period,Time,Tiempo,Team,Event,Outcome\n1,7:00,0:12,A,Shot,Goal\n"
    _, rows, errors, _ = merge_csv_files([("x.csv", text.encode())], time_column="chrono")
    assert rows == [] and "chrono" in errors[0]


def test_preamble_lines_are_skipped_with_declared_column():
    text = "Feuille de match\nLieu,Paris\nPeriod,Time,Team,Cap,Event,Outcome\n1,1:00,A,5,Shot,Goal\n"
    _, rows, errors, _ = merge_csv_files([("pre.csv", text.encode())], time_column="temps_ecoule")
    assert errors == [] and rows[0]["chrono"] == 420.0


def test_invalid_declaration_is_refused():
    assert normalize_time_column("") is None
    assert normalize_time_column("Temps écoulé") == "_ecoule"
    with pytest.raises(ValueError):
        normalize_time_column("peut-etre")


def test_excel_time_cells_in_declared_column_are_read_as_times():
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Period", "Time", "Team", "Event", "Outcome"])
    ws.append([1, dt.time(0, 7, 0), "A", "Shot", "Goal"])
    ws.append([2, dt.time(0, 2, 30), "B", "Shot", "Goal"])
    for row in ws.iter_rows(min_row=2):
        row[1].number_format = "mm:ss"
    buf = io.BytesIO()
    wb.save(buf)
    _, rows, errors, _ = merge_csv_files([("m.xlsx", buf.getvalue())], time_column="chrono")
    assert errors == []   # avant : nombre décimal Excel (0,0048…) lu comme chrono
    assert sorted((r["periode"], r["chrono"]) for r in rows) == [(1, 420.0), (2, 150.0)]


# --- routes ---------------------------------------------------------------------------------------------------------

def _client():
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    r = client.post("/register", data={"name": "Coach", "email": f"p2357-{uuid.uuid4().hex[:10]}@example.com",
                                       "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303
    return client


def _coding(opponent):
    from sqlalchemy import select
    from db import SessionLocal
    from match_stats_models import MatchStatCoding
    from models import Match
    with SessionLocal() as db:
        match = db.scalar(select(Match).where(Match.opponent == opponent))
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == match.id)) if match else None
        return match, coding


def test_new_analysis_from_stats_files_with_declared_time_column():
    client = _client()
    opponent = f"Adv {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": opponent,
                                               "colonne_temps": "temps_ecoule"},
                    files=[("files", ("en.csv", CSV.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code in (200, 303), r.text
    match, coding = _coding(opponent)
    assert coding is not None and coding.event_count == 3


def test_invalid_time_declaration_creates_nothing():
    client = _client()
    opponent = f"Adv {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", data={"team_name": "Eq", "opponent": opponent, "colonne_temps": "bof"},
                    files=[("files", ("en.csv", CSV.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code == 400
    assert _coding(opponent)[0] is None


def test_forms_offer_the_time_column_choice():
    client = _client()
    assert 'name="colonne_temps"' in client.get("/matches/new").text
    opponent = f"Adv {uuid.uuid4().hex[:6]}"
    client.post("/stats/import/new", data={"team_name": "Eq", "opponent": opponent, "colonne_temps": "chrono"},
                files=[("files", ("en.csv", CSV.encode(), "text/csv"))])
    match, _ = _coding(opponent)
    assert 'name="colonne_temps"' in client.get(f"/matches/{match.id}/codage").text
    assert 'name="colonne_temps"' in client.get(f"/matches/{match.id}/analysis/result").text


def test_json_export_with_time_key_uses_the_declaration():
    import json
    raw = json.dumps([{"period": 1, "time": "7:00", "team": "A", "player": 5, "event": "Goal"},
                      {"period": 2, "time": "1:00", "team": "B", "player": 3, "event": "Shot", "outcome": "saved"}])
    assert merge_csv_files([("e.json", raw.encode())])[1] == []
    _, rows, errors, _ = merge_csv_files([("e.json", raw.encode())], time_column="temps_ecoule")
    assert errors == [] and sorted(r["chrono"] for r in rows) == [60.0, 420.0]


def test_minute_column_is_never_declarable():
    # « Minute » = le plus souvent des minutes entières (« 5 » lu 5 s) : reste refusée, sans proposer le choix.
    text = "Period,Minute,Team,Event\n1,5,A,Goal\n"
    _, rows, errors, _ = merge_csv_files([("m.csv", text.encode())], time_column="temps_ecoule")
    assert rows == [] and "chrono" in errors[0] and "choisir à l'import" not in errors[0]


def test_integer_elapsed_times_are_flagged_as_probable_minutes():
    text = "Period,Time,Team,Event\n1,5,A,Goal\n1,3,B,Goal\n1,2,B,Goal\n"
    conflicts = []
    _, rows, _, _ = merge_csv_files([("m.csv", text.encode())], conflicts=conflicts, time_column="temps_ecoule")
    assert len(rows) == 3   # rien converti d'office…
    assert any("temps écoulés sont des nombres entiers" in c for c in conflicts)   # …mais signalé « à vérifier »
