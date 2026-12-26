"""P1-1100 : feuille par joueuse d'UN quart importée EN MÊME TEMPS que les actions (« actions.csv » + « Q1.csv »), puis les autres quarts
ajoutés un par un (« Ajouter ») : avant, le 1er quart n'était pas gardé (chemin « actions + feuille ») et chaque quart ajouté était refusé
« valeurs différentes », alors que le point à vérifier promettait la somme (P1-1090). Même résultat maintenant que sans actions."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_period_player_sheets_added_one_by_one_p1_1090 as base

ACT = b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,tir,but\n"


def test_quarter_imported_with_actions_then_others_added_are_summed():
    client = base._client()
    for order in ((1, 2, 3, 4), (3, 4, 1, 2)):
        mid = base._new(client)
        r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, headers={"accept": "application/json"},
                        files=[("files", ("actions.csv", ACT, "text/csv")),
                               ("files", (f"Q{order[0]}.csv", base.Q[order[0]].encode(), "text/csv"))])
        assert r.status_code == 200, r.text[:400]
        for i, q in enumerate(order[1:]):
            out = base._import(client, mid, [(f"Q{q}.csv", base.Q[q])], "ajouter")
            assert not out["erreurs"], out
            if i < 2:
                assert any("Rien n'est additionné" in w for w in out["points_a_verifier_feuille"]), out
                assert "une partie du match seulement" in client.get(f"/matches/{mid}/statistiques").text
        assert any("somme des feuilles par joueuse P1, P2, P3, P4" in w for w in out["points_a_verifier_feuille"]), out
        assert [r[2:] for r in base._box(mid)] == [(4, 7), (2, 4)]
        page = client.get(f"/matches/{mid}/statistiques").text
        assert "une partie du match seulement" not in page
