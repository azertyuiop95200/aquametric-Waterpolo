"""P2-370 : penalty / exclusion « commis » ou « provoqué » écrits dans la langue de l'export.

Avant : « Penalti cometido », « Rigore procurato », « Expulsión provocada » = « type inconnu » (faute perdue).
Un « provoqué » est rangé comme « Penalty drawn » : la faute va à l'adversaire, la joueuse qui l'obtient en joueur2.
« recibido » / « subito » (faute subie OU sanction reçue selon les feuilles) ne sont jamais lus.
"""
import pytest

from analytics.app_bridge import merge_csv_files


def _one(event):
    text = f"Period,Clock,Team,Cap,Event\n1,7:00,A,5,{event}\n"
    _, rows, errors, _ = merge_csv_files([("x.csv", text.encode())])
    return rows, errors


@pytest.mark.parametrize("event,kind", [
    ("Penalti cometido", "penalty_concede"), ("Rigore commesso", "penalty_concede"),
    ("Strafwurf verursacht", "penalty_concede"), ("Expulsión cometida", "exclusion"),
])
def test_committed_foul_stays_with_its_team(event, kind):
    rows, errors = _one(event)
    assert errors == []
    assert [(r["equipe"], r["joueur"], r["joueur2"], r["type"]) for r in rows] == [("A", "5", "", kind)]


@pytest.mark.parametrize("event,kind", [
    ("Penalti provocado", "penalty_concede"), ("Rigore procurato", "penalty_concede"),
    ("Strafwurf herausgeholt", "penalty_concede"), ("Expulsión provocada", "exclusion"),
    ("Espulsione guadagnata", "exclusion"), ("Isključenje izboreno", "exclusion"),
])
def test_drawn_foul_goes_to_the_opponent_like_english_drawn(event, kind):
    rows, errors = _one(event)
    assert errors == []
    assert [(r["equipe"], r["joueur"], r["joueur2"], r["type"]) for r in rows] == [("B", "", "5", kind)]
    english = _one("Penalty drawn" if kind == "penalty_concede" else "Exclusion drawn")[0]
    assert [(r["equipe"], r["joueur2"], r["type"]) for r in english] == [("B", "5", kind)]


@pytest.mark.parametrize("event", ["Penalti recibido", "Rigore subito", "Expulsión recibida"])
def test_ambiguous_participles_are_never_read(event):
    rows, errors = _one(event)
    assert rows == [] and errors
