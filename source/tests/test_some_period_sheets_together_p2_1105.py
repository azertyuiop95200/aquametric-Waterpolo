"""P2-1105 : feuilles par joueuse de PLUSIEURS périodes importées ensemble, mais pas toutes (« Q1.csv » + « Q2.csv ») : avant, réunies ligne à
ligne (le 2e quart « ignoré » en erreurs) avec « période(s) non lue(s), déclarer la période » alors qu'elles étaient lues et gardées (P1-1090).
Maintenant : aucune erreur, la note dit ce qui manque, la feuille affichée est celle du 1er quart, et les quarts ajoutés ensuite sont additionnés."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_period_player_sheets_added_one_by_one_p1_1090 as base


def test_two_quarters_together_then_the_two_others():
    client = base._client()
    mid = base._new(client)
    out = base._import(client, mid, [("Q2.csv", base.Q[2]), ("Q1.csv", base.Q[1])], "remplacer")
    assert not out["erreurs"], out
    assert any("manque(nt) : P3, P4" in w and "« Q1.csv »" in w for w in out["points_a_verifier_feuille"]), out
    assert not any("période(s) non lue(s)" in w for w in out["points_a_verifier_feuille"]), out
    assert [r[2:] for r in base._box(mid)] == [(1, 2), (0, 1)]
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "une partie du match seulement" in page and "Q1.csv" in page
    out = base._import(client, mid, [("Q3.csv", base.Q[3]), ("Q4.csv", base.Q[4])], "ajouter")
    assert any("somme des feuilles par joueuse P1, P2, P3, P4" in w for w in out["points_a_verifier_feuille"]), out
    assert [r[2:] for r in base._box(mid)] == [(4, 7), (2, 4)]
