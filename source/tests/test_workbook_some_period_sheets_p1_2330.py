"""P1-2330 : classeur .xlsx avec seulement les onglets « Q1 », « Q2 » (feuilles par joueuse de période, sonde 673) : avant, réunis comme
UNE feuille du match — lignes de Q2 rejetées « déjà présente avec des valeurs différentes », en-tête « Score final 1 – 0 … fichier
importé faux », et « nommer chaque feuille du classeur Q1, Q2, Q3, Q4 » alors qu'elles l'étaient. Maintenant traités comme des fichiers
séparés « Q1.csv » + « Q2.csv » (P2-1105) : gardés, rien n'est additionné tant qu'une période manque, puis additionnés quand Q3 et Q4
sont ajoutés (classeur ou fichiers)."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_period_player_sheets_added_one_by_one_p1_1090 as base
from tests.test_workbook_team_sheet_with_actions_p2_799 import _xlsx  # noqa: E402


def _rows(text):
    return [[int(c) if c.isdigit() else c for c in ln.split(";")] for ln in text.strip().splitlines()]


def _import_book(client, mid, name, quarters, mode):
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": mode},
                    files=[("files", (name, _xlsx([(f"Q{q}", _rows(base.Q[q])) for q in quarters]),
                                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))],
                    headers={"accept": "application/json"})
    assert r.status_code == 200, r.text[:400]
    return r.json()


def test_book_with_two_quarter_sheets_kept_then_summed():
    client = base._client()
    mid = base._new(client)
    out = _import_book(client, mid, "stats.xlsx", (1, 2), "remplacer")
    assert not out["erreurs"], out  # avant : 2 lignes de Q2 « déjà présente … valeurs différentes — ligne ignorée »
    notes = out["points_a_verifier_feuille"]
    assert any("manque(nt) : P3, P4" in w and "« stats.xlsx › Q1 »" in w for w in notes), out
    assert not any("période(s) non lue(s)" in w for w in notes), out
    assert [r[2:] for r in base._box(mid)] == [(1, 2), (0, 1)]  # feuille de Q1 affichée, c'est dit
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "une partie du match seulement" in page
    out = _import_book(client, mid, "suite.xlsx", (3, 4), "ajouter")
    assert any("somme des feuilles par joueuse P1, P2, P3, P4" in w for w in out["points_a_verifier_feuille"]), out
    assert [r[2:] for r in base._box(mid)] == [(4, 7), (2, 4)]


def test_full_book_q1_q4_unchanged():
    client = base._client()
    mid = base._new(client)
    out = _import_book(client, mid, "stats.xlsx", (1, 2, 3, 4), "remplacer")
    assert not out["erreurs"], out
    assert [r[2:] for r in base._box(mid)] == [(4, 7), (2, 4)]
