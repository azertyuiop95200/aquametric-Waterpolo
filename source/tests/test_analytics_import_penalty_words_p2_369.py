"""P2-369 : « penalty » écrit dans d'autres langues (penalti, rigore, Strafwurf, ötös, peterac) dans un fichier de stats.

Avant : « Gol de penalti », « Rigore parato », « Strafwurf Tor » = « type inconnu » (ligne perdue). Le mot est lu
exactement comme « penalty » : seul et sans issue, il reste refusé (tir, penalty concédé ou obtenu ? jamais deviné).
"""
import pytest

from analytics.app_bridge import merge_csv_files


def _one(event, extra_cols='', extra_vals=''):
    text = f"Period,Clock,Team,Cap,Event{extra_cols}\n1,7:00,A,5,{event}{extra_vals}\n"
    _, rows, errors, _ = merge_csv_files([("x.csv", text.encode())])
    return rows, errors


@pytest.mark.parametrize("event,issue", [
    ("Gol de penalti", "but"), ("Penalti - Gol", "but"), ("Rigore - Gol", "but"), ("Gol su rigore", "but"),
    ("Rigore parato", "arret"), ("Strafwurf Tor", "but"), ("Ötös gól", "but"), ("Peterac gol", "but"),
    ("Gol de penal", "but"), ("Strafworp doelpunt", "but"),
])
def test_foreign_penalty_shot_in_type_cell(event, issue):
    rows, errors = _one(event)
    assert errors == []
    assert [(r["type"], r["issue"], r["situation"]) for r in rows] == [("tir", issue, "penalty")]


def test_foreign_penalty_type_with_issue_column():
    rows, errors = _one("Penalti", ",Outcome", ",Gol")
    assert errors == [] and [(r["type"], r["issue"], r["situation"]) for r in rows] == [("tir", "but", "penalty")]


def test_foreign_penalty_as_situation_column():
    rows, errors = _one("Shot", ",Situation,Outcome", ",Rigore,Gol")
    assert errors == [] and rows[0]["situation"] == "penalty"


@pytest.mark.parametrize("event", ["Penalti", "Rigore", "Tiro de penalti"])
def test_bare_foreign_penalty_stays_refused_with_reason(event):
    rows, errors = _one(event)
    assert rows == []
    assert "sans issue" in errors[0] and "type inconnu" not in errors[0]


@pytest.mark.parametrize("period", ["Penaltis", "Rigori"])
def test_shootout_period_words(period):
    text = f"Period,Clock,Team,Cap,Event,Outcome\n1,7:00,A,5,Shot,Goal\n{period},,A,5,Shot,Goal\n"
    _, rows, errors, _ = merge_csv_files([("x.csv", text.encode())])
    assert errors == []
    assert sorted(str(r["periode"]) for r in rows) == ["1", "9"]
