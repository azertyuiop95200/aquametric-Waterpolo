"""P3-2331 : classeur partiel à onglets par équipe ET par période (« Granville Q1 », « Lille Q1 », « Granville Q2 », « Lille Q2 », sans colonne
Equipe) : le refus (400) est juste — rien n'est deviné ni additionné tant qu'une période manque —, mais le message disait « période(s) non
lue(s) … nommer chaque feuille du classeur Q1, Q2, Q3, Q4 » et, par onglet, « colonne equipe absente … nommer le fichier comme l'équipe »,
alors que chaque onglet porte l'équipe et la période. Il dit maintenant ce qui a été lu et ce qui manque."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_period_player_sheets_added_one_by_one_p1_1090 as base
from tests.test_workbook_team_sheet_with_actions_p2_799 import _xlsx  # noqa: E402

G = {1: (1, 2, 0, 1), 2: (2, 3, 1, 1), 3: (0, 1, 1, 2), 4: (1, 1, 0, 0)}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _sheet(team, q, with_team=False):
    g = G[q]
    head = (["Equipe"] if with_team else []) + ["Bonnet", "Buts", "Tirs"]
    row = [5, g[0], g[1]] if team == "Granville" else [4, g[2], g[3]]
    return [head, ([team] if with_team else []) + row]


def _post(client, mid, tabs, with_team=False):
    book = _xlsx([(f"{t} Q{q}", _sheet(t, q, with_team)) for t, q in tabs])
    return client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"},
                       files=[("files", ("stats.xlsx", book, XLSX))], headers={"accept": "application/json"})


def test_partial_team_period_tabs_refusal_says_what_was_read():
    # P1-2340 : chaque période ayant ses deux onglets d'équipe, le classeur n'est plus refusé : onglets réunis par période et gardés
    # (comme « Q1 », « Q2 », P1-2330) ; le message ne dit toujours ni « colonne equipe absente » ni « nommer chaque feuille Q1… ».
    client = base._client()
    mid = base._new(client)
    r = _post(client, mid, [(t, q) for q in (1, 2) for t in ("Granville", "Lille")])
    assert r.status_code == 200, r.text[:400]
    out = r.json()
    text = " ".join(out["points_a_verifier_feuille"] + out["erreurs"])
    assert "P1 = « Granville Q1 » + « Lille Q1 » ; P2 = « Granville Q2 » + « Lille Q2 »" in text, text
    assert "manque(nt) : P3, P4" in text and "Rien n'est additionné" in text, text
    assert "colonne equipe absente" not in text, text  # avant : 4 fois « nommer le fichier comme l'équipe »
    assert "nommer chaque feuille du classeur Q1" not in text, text
    assert "période(s) non lue(s)" not in text, text
    assert [row[2:] for row in base._box(mid)] == [(1, 2), (0, 1)]  # feuille de Q1, dite d'une partie du match


def test_uneven_teams_missing_listed_per_team():
    client = base._client()
    mid = base._new(client)
    r = _post(client, mid, [("Granville", 1), ("Granville", 2), ("Lille", 1)])
    assert r.status_code == 400, r.text[:400]
    detail = r.json()["detail"]
    assert "manque(nt) : Granville P3, P4 ; Lille P2, P3, P4" in detail, detail


def test_full_team_period_book_unchanged():
    client = base._client()
    mid = base._new(client)
    r = _post(client, mid, [(t, q) for q in (1, 2, 3, 4) for t in ("Granville", "Lille")])
    assert r.status_code == 200, r.text[:400]
    assert not r.json()["erreurs"], r.json()
    assert [row[2:] for row in base._box(mid)] == [(4, 7), (2, 4)]


def test_partial_tabs_with_team_column_not_called_imported_as_nothing():
    client = base._client()
    mid = base._new(client)
    r = _post(client, mid, [(t, q) for q in (1, 2) for t in ("Granville", "Lille")], with_team=True)
    assert r.status_code == 200, r.text[:400]  # P1-2340 : onglets avec colonne Equipe gardés par période (plus réunis comme le match)
    notes = r.json()["points_a_verifier_feuille"]
    assert any("manque(nt) : P3, P4" in w and "Rien n'est additionné" in w for w in notes), notes
    assert not any("réunis comme une seule feuille" in w for w in notes), notes
    assert not any("Rien n'a été importé" in w for w in notes), notes
