"""P2-1110 : tableaux d'équipes de QUELQUES quarts (« Q1.csv » + « Q2.csv » + « Q3.csv ») importés ensemble, avec ou sans actions : refusés
« scores différents … déclarer la période de chaque fichier » alors que la période de chaque fichier était lue dans son nom, et que la déclarer
ne suffisait pas (P4 manquante). Le refus dit maintenant les périodes lues, celles qui manquent et comment compléter (refus inchangé, P2-1106)."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_team_period_sheets_added_one_by_one_p1_1091 as base
import test_team_period_sheets_with_actions_p1_1101 as withact


def _post(client, files):
    return client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                       data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"},
                       headers={"accept": "application/json"}, follow_redirects=False)


def test_three_quarter_tables_alone_refusal_names_read_and_missing_periods():
    r = _post(base._client(), [(f"Q{q}.csv", base.P[q]) for q in (1, 2, 3)])
    assert r.status_code == 400
    assert "scores différents" in r.text  # refus inchangé
    assert "Périodes lues dans les noms des fichiers : P1, P2, P3" in r.text and "manque(nt) : P4" in r.text


def test_two_quarter_tables_with_actions_note_names_missing_periods():
    r = _post(base._client(), [("actions.csv", withact._actions())] + [(f"Q{q}.csv", base.P[q]) for q in (3, 1)])
    assert r.status_code == 200, r.text[:300]
    note = r.json()["tableau_equipes_note"]
    assert "non enregistré" in note and "P1, P3" in note and "manque(nt) : P2, P4" in note


def test_tables_without_period_in_name_keep_old_message():
    r = _post(base._client(), [("a.csv", base.P[1]), ("b.csv", base.P[2])])
    assert r.status_code == 400 and "scores différents" in r.text and "Périodes lues" not in r.text
