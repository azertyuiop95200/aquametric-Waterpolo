"""P1-1101 : tableaux de totaux PAR ÉQUIPE nommés par leur seul quart (« Q1.csv ») importés AVEC des actions, puis les autres quarts ajoutés
un par un (« Ajouter ») : avant, « Q1.csv » était enregistré comme le match entier sans un mot, chaque quart était comparé à TOUT le codage
(faux « écart ») et les quarts ajoutés étaient refusés « scores différents ». Même règle maintenant que sans actions (P1-1091)."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_team_period_sheets_added_one_by_one_p1_1091 as base

# buts codés : Rouen 2 + 3 + 1 + 3, Nice 1 + 2 + 2 + 2 (mêmes scores que les tableaux de base.P)
GOALS = {1: (2, 1), 2: (3, 2), 3: (1, 2), 4: (3, 2)}


def _actions():
    rows, t = ["periode,chrono,equipe,joueur,type,issue"], 0
    for q, (a, b) in GOALS.items():
        for team, n in (("Rouen", a), ("Nice", b)):
            for i in range(n):
                t += 1
                rows.append(f"{q},{7 - (t % 6)}:{10 + i:02d},{team},{5 if team == 'Rouen' else 4},tir,but")
    return "\n".join(rows) + "\n"


def test_quarter_with_actions_then_others_added_equal_tables_together():
    client = base._client()
    expected = base._core(base._sheet(base._new(client, [(f"Q{q}.csv", base.P[q]) for q in base.P])))
    for order in ((1, 2, 3, 4), (4, 2, 1, 3)):
        mid = base._new(client, [("actions.csv", _actions()), (f"Q{order[0]}.csv", base.P[order[0]])])
        first = base._sheet(mid)
        assert any("tableau d'un seul quart" in v for v in first.get("verifier") or []), first
        for i, q in enumerate(order[1:]):
            r = base._add(client, mid, [(f"Q{q}.csv", base.P[q])])
            assert r.status_code == 200, r.text[:300]
            out = r.json()
            # chaque quart comparé aux buts codés de SON quart : aucun faux écart
            assert not [c for c in out["conflits"] if "Q" in c and "écart" in c], out["conflits"]
            if i < 2:
                assert any("partie du match seulement" in v for v in base._sheet(mid).get("verifier") or [])
                assert base._core(base._sheet(mid))[0] == base._core(first)[0]
        assert base._core(base._sheet(mid)) == expected


def test_four_quarters_with_actions_together_are_summed():
    client = base._client()
    expected = base._core(base._sheet(base._new(client, [(f"Q{q}.csv", base.P[q]) for q in base.P])))
    mid = base._new(client, [("actions.csv", _actions())] + [(f"Q{q}.csv", base.P[q]) for q in base.P])
    assert base._core(base._sheet(mid)) == expected


def test_first_quarter_with_actions_is_compared_to_its_quarter_only():
    client = base._client()
    mid = base._new(client, [("actions.csv", _actions())])
    r = base._add(client, mid, [("Q1.csv", base.P[1])])
    assert r.status_code == 200, r.text[:300]
    assert not [c for c in r.json()["conflits"] if "Q" in c and "écart" in c], r.json()["conflits"]
