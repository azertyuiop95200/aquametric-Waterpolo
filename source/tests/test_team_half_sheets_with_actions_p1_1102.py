"""P1-1102 : tableau d'équipes d'une MI-TEMPS (« MT1.csv ») à côté des actions : avant, comparé à TOUT le codage (faux « écart ») ;
maintenant comparé aux buts codés de ses deux quarts, et la 2e mi-temps ajoutée ensuite est additionnée (comme sans actions)."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_team_period_sheets_added_one_by_one_p1_1091 as base
import test_team_period_sheets_with_actions_p1_1101 as withact

MT = {1: "Statistique;Rouen;Nice\nButs;5;3\nTirs;13;9\n", 2: "Statistique;Rouen;Nice\nButs;4;4\nTirs;13;11\n"}


def test_half_tables_with_actions_compared_to_their_quarters_and_summed():
    client = base._client()
    expected = base._core(base._sheet(base._new(client, [("MT1.csv", MT[1]), ("MT2.csv", MT[2])])))
    assert expected[0]["A"]["buts"] == 9 and expected[0]["B"]["buts"] == 7
    mid = base._new(client, [("actions.csv", withact._actions())])
    r = base._add(client, mid, [("MT1.csv", MT[1])])
    assert r.status_code == 200, r.text[:300]
    assert not [c for c in r.json()["conflits"] if "MT1" in c and "écart" in c], r.json()["conflits"]
    assert any("une seule mi-temps" in v for v in base._sheet(mid).get("verifier") or [])
    r = base._add(client, mid, [("MT2.csv", MT[2])])
    assert r.status_code == 200, r.text[:300]
    assert not [c for c in r.json()["conflits"] if "MT2" in c and "écart" in c], r.json()["conflits"]
    assert base._core(base._sheet(mid))[0] == expected[0]


def test_wrong_half_table_beside_actions_is_still_said():
    client = base._client()
    mid = base._new(client, [("actions.csv", withact._actions())])
    r = base._add(client, mid, [("MT1.csv", MT[2])])  # 4 – 4 au lieu de 5 – 3 codés en P1–P2
    assert any("MT1 (P1–P2)" in c and "écart" in c for c in r.json()["conflits"]), r.json()["conflits"]
