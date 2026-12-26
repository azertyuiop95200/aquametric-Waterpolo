"""P2-1112 : tableau d'équipes « Q2.csv » AJOUTÉ à un tableau du match ENTIER déjà enregistré (avec ou sans actions) : refus « scores différents …
déclarer la période » sans dire que la période était lue ni que le tableau du match restait inchangé. Le refus le dit maintenant."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_team_period_sheets_added_one_by_one_p1_1091 as base
import test_team_period_sheets_with_actions_p1_1101 as withact

FULL = "Statistique;Rouen;Nice\nButs;9;7\nTirs;26;20\n"


def test_quarter_table_added_to_full_table_without_actions():
    client = base._client()
    mid = base._new(client, [("match.csv", FULL)])
    r = base._add(client, mid, [("Q2.csv", base.P[2])])
    assert r.status_code == 400 and "scores différents" in r.text
    assert "Périodes lues dans les noms des fichiers : P2" in r.text and "match ENTIER est déjà enregistré" in r.text
    assert base._sheet(mid)["A"]["buts"] == 9


def test_quarter_table_added_to_full_table_with_actions():
    client = base._client()
    mid = base._new(client, [("match.csv", FULL), ("actions.csv", withact._actions())])
    r = base._add(client, mid, [("Q2.csv", base.P[2])])
    assert r.status_code == 200, r.text[:300]
    note = r.json()["tableau_equipes_note"]
    assert "non enregistré" in note and "match ENTIER est déjà enregistré" in note and "manque(nt) : P1, P3, P4" in note
    assert base._sheet(mid)["A"]["buts"] == 9


def test_other_full_table_added_keeps_plain_refusal():
    client = base._client()
    mid = base._new(client, [("match.csv", FULL)])
    r = base._add(client, mid, [("autre.csv", base.P[2])])
    assert r.status_code == 400 and "scores différents" in r.text and "Périodes lues" not in r.text
