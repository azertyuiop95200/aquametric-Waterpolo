"""P2-115 : catégories de buts / tirs des feuilles World Aquatics (Action, Extra, 5m, Centre, Counter)."""
from analytics import app_bridge, events

HEAD = "Period,Clock,Team,Cap,Event,Outcome,Situation\n"


def _read(lines):
    _, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", (HEAD + lines).encode())])
    return [(r["type"], r["issue"], r["situation"]) for r in rows], errors


def test_wa_goal_categories_are_read_with_their_situation():
    rows, errors = _read("1,7:00,A,5,Action goal,,\n1,6:00,A,6,Extra player goal,,\n1,5:00,A,7,5m goal,,\n"
                         "1,4:00,A,2,Centre goal,,\n1,3:00,A,3,Counter goal,,\n")
    assert errors == []
    assert rows == [("tir", "but", "jeu_place"), ("tir", "but", "superiorite"), ("tir", "but", "penalty"),
                    ("tir", "but", "centre"), ("tir", "but", "contre_attaque")]


def test_wa_situation_words_on_shots():
    rows, errors = _read("1,7:00,A,5,Shot,Saved,Extra\n1,6:00,A,6,Shot,Missed,Action\n1,5:00,A,2,Shot,Goal,Centre forward\n"
                         "1,4:00,A,7,Shot,Goal,5m\n")
    assert errors == []
    assert rows == [("tir", "arret", "superiorite"), ("tir", "hors_cadre", "jeu_place"), ("tir", "but", "centre"),
                    ("tir", "but", "penalty")]


def test_contradiction_between_goal_category_and_situation_is_rejected_not_settled():
    rows, errors = _read("1,7:00,A,5,Extra player goal,,Action\n")
    assert rows == [] and errors


def test_goal_categories_count_in_situation_stats():
    _, rows, errors, _ = app_bridge.merge_csv_files(
        [("f.csv", (HEAD + "1,7:00,A,5,Extra player goal,,\n1,6:00,A,6,Action goal,,\n").encode())])
    stats = events.compute(rows)
    assert stats["equipes"]["A"]["buts"] == 2


# P2-117 : séance de tirs au but nommée en toutes lettres dans la colonne période.
def test_shootout_period_names_are_read():
    for name in ("Penalties", "Shoot-out", "Séance de tirs au but", "Penalty shoot-out"):
        _, rows, errors, _ = app_bridge.merge_csv_files(
            [("f.csv", f"Period,Clock,Team,Cap,Event,Outcome\n4,0:30,A,5,Shot,Goal\n{name},,B,4,Shot,Goal\n".encode())])
        assert errors == [], name
        assert rows[1]["situation"] == "tirs_au_but", name


# P2-118 : issues de tir non ambiguës lues ; les ambiguës restent refusées.
def test_unambiguous_shot_outcomes_are_read():
    expected = {"Scored": "but", "Over": "hors_cadre", "Au-dessus": "hors_cadre", "Bar": "poteau", "Montant": "poteau",
                "Block": "contre", "Keeper save": "arret"}
    for outcome, issue in expected.items():
        rows, errors = _read(f"1,6:45,A,5,Shot,{outcome},\n")
        assert errors == [] and rows == [("tir", issue, "jeu_place")], outcome
    for outcome in ("Off", "On target", "Sauvé", "Raté"):
        rows, errors = _read(f"1,6:45,A,5,Shot,{outcome},\n")
        assert rows == [] and errors, outcome


# P2-124 : formulations françaises courantes (« bloqué », « parade », « arrêté par la gardienne »…).
def test_french_shot_outcome_phrases_are_read():
    expected = {"Bloqué": "contre", "Tir bloqué": "contre", "Parade": "arret", "Arrêté par la gardienne": "arret",
                "Arrêt du gardien": "arret", "Tir hors cadre": "hors_cadre", "Tir marqué": "but"}
    for outcome, issue in expected.items():
        rows, errors = _read(f"1,6:45,A,5,Shot,{outcome},\n")
        assert errors == [] and rows == [("tir", issue, "jeu_place")], outcome
    rows, errors = _read("1,6:45,A,5,Shot,Raté,\n")
    assert rows == [] and "attendu : arret, but, contre, hors_cadre, poteau" in errors[0]
