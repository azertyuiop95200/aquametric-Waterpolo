"""P1-2340 : classeur partiel à onglets par équipe ET par période (« Granville Q1 », « Lille Q1 », « Granville Q2 », « Lille Q2 ») :
avant, avec une colonne Equipe, importé avec les totaux de Q1 seuls comme totaux du match (lignes de Q2 « déjà présente … valeurs
différentes — ligne ignorée »), sans le bandeau « une partie du match seulement » ; sans colonne Equipe, refusé. Les deux onglets d'une
même période sont maintenant réunis en une feuille de période, gardée comme les onglets « Q1 », « Q2 » (P1-2330), puis additionnée
quand Q3 et Q4 sont ajoutés."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

import test_period_player_sheets_added_one_by_one_p1_1090 as base
from tests.test_team_period_tabs_partial_p3_2331 import _post, _xlsx, XLSX, _sheet


def _add(client, mid, tabs, with_team):
    book = _xlsx([(f"{t} Q{q}", _sheet(t, q, with_team)) for t, q in tabs])
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("suite.xlsx", book, XLSX))], headers={"accept": "application/json"})
    assert r.status_code == 200, r.text[:400]
    return r.json()


@pytest.mark.parametrize("with_team", [True, False])
def test_partial_team_tabs_kept_then_summed(with_team):
    client = base._client()
    mid = base._new(client)
    r = _post(client, mid, [(t, q) for q in (1, 2) for t in ("Granville", "Lille")], with_team=with_team)
    assert r.status_code == 200, r.text[:400]
    out = r.json()
    assert not out["erreurs"], out  # avant : lignes de Q2 « déjà présente … valeurs différentes — ligne ignorée »
    notes = out["points_a_verifier_feuille"]
    assert any("manque(nt) : P3, P4" in w and "Rien n'est additionné" in w for w in notes), notes
    assert any("réunis en une feuille de cette période" in w and "« Granville Q2 » + « Lille Q2 »" in w for w in notes), notes
    assert not any("réunis comme une seule feuille" in w for w in notes), notes
    assert [row[2:] for row in base._box(mid)] == [(1, 2), (0, 1)]  # feuille de Q1 affichée, c'est dit
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "une partie du match seulement" in page
    out = _add(client, mid, [(t, q) for q in (3, 4) for t in ("Granville", "Lille")], with_team)
    assert any("somme des feuilles par joueuse P1, P2, P3, P4" in w for w in out["points_a_verifier_feuille"]), out
    assert [row[2:] for row in base._box(mid)] == [(4, 7), (2, 4)]
