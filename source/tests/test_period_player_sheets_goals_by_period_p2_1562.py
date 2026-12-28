"""P2-1562 : feuilles par joueuse d'une période (« Q1.csv » … « Q4.csv ») additionnées en feuille du match : leurs buts par période
étaient perdus. Écart de buts avec le codage dit seulement au total (« Granville : 3 buts sur la feuille importée, 2 dans le codage »),
suivi de « Périodes 3, 4 sans événement codé : … une partie de ces écarts peut venir du codage incomplet » alors que les feuilles de
P3 / P4 ne comptent aucun but et que l'écart est en P1 (sonde du passage 590 : vidéo en deux parties + feuilles par période).
Maintenant : buts de chaque feuille de période gardés, comparés aux buts codés de la même période."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import box_score

NAMES = {"A": "Granville", "B": "Lille"}
ACT = b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,tir,but\n"
Q = {1: "Equipe;Bonnet;Buts;Tirs\nGranville;5;1;2\nLille;4;0;1\n", 2: "Equipe;Bonnet;Buts;Tirs\nGranville;5;2;3\nLille;4;1;1\n",
     3: "Equipe;Bonnet;Buts;Tirs\nGranville;5;0;1\nLille;4;1;2\n", 4: "Equipe;Bonnet;Buts;Tirs\nGranville;5;1;1\nLille;4;0;0\n"}


def _events(*goals):
    return [{"periode": p, "type": "tir", "issue": "but", "equipe": T} for p, T in goals]


def test_period_goal_totals_and_checks_pure():
    declared = [(f"Q{p}.csv", p, Q[p]) for p in Q]
    from analytics.app_bridge import team_aliases
    goals = box_score.period_goal_totals(declared, team_aliases("Granville", "Lille"), names=NAMES)
    assert goals == {1: {"A": 1, "B": 0}, 2: {"A": 2, "B": 1}, 3: {"A": 0, "B": 1}, 4: {"A": 1, "B": 0}}
    assert box_score.period_goal_totals(declared, names=NAMES) == {}  # équipes non reconnues : rien
    # P1 et P2 codées : écart en P2 seulement ; P3 et P4 non codées : buts de leurs feuilles dits
    msgs = box_score.period_goal_checks(goals, _events((1, "A"), (2, "B")), NAMES)
    assert msgs[0] == ("P2 : Granville 2 buts sur la feuille de P2, 0 codé (feuille de la période comparée aux buts codés de "
                       "cette période).")
    assert any(m.startswith("P3 : Lille 1 but sur la feuille de P3, non codé") for m in msgs), msgs
    assert any(m.startswith("P4 : Granville 1 but sur la feuille de P4, non codé") for m in msgs), msgs
    assert not any(m.startswith("P1") for m in msgs)
    # périodes non codées sans but sur leurs feuilles : dit seulement à côté d'un écart
    zero = {1: {"A": 2, "B": 0}, 2: {"A": 0, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
    msgs = box_score.period_goal_checks(zero, _events((1, "A"), (2, "B")), NAMES)
    assert msgs == ["P1 : Granville 2 buts sur la feuille de P1, 1 codé (feuille de la période comparée aux buts codés de cette période).",
                    "P3, P4 sans action codée : aucun but sur leurs feuilles de période (les écarts de buts ne viennent pas de ces périodes)."]
    assert box_score.period_goal_checks(zero, _events((1, "A"), (1, "A"), (2, "B")), NAMES) == []
    # aucun tir codé (fautes seules) : buts non codés, rien n'est comparé ; buts illisibles d'une équipe : jamais comptés zéro
    assert box_score.period_goal_checks(zero, [{"periode": 1, "type": "exclusion", "equipe": "A"}], NAMES) == []
    partial = {1: {"A": None, "B": 3}}
    assert box_score.period_goal_checks(partial, _events((1, "B")), NAMES) == [
        "P1 : Lille 3 buts sur la feuille de P1, 1 codé (feuille de la période comparée aux buts codés de cette période)."]


def _client():
    import test_period_player_sheets_added_one_by_one_p1_1090 as base
    return base


def test_stats_page_compares_goals_period_by_period():
    base = _client()
    client = base._client()
    # quatre feuilles de période importées avec les actions, puis une par une après les actions (P1-1100)
    together = base._new(client)
    r = client.post(f"/matches/{together}/codage/import", data={"mode": "remplacer"}, headers={"accept": "application/json"},
                    files=[("files", ("actions.csv", ACT, "text/csv"))] + [("files", (f"Q{q}.csv", Q[q].encode(), "text/csv")) for q in Q])
    assert r.status_code == 200, r.text[:400]
    one_by_one = base._new(client)
    r = client.post(f"/matches/{one_by_one}/codage/import", data={"mode": "remplacer"}, headers={"accept": "application/json"},
                    files=[("files", ("actions.csv", ACT, "text/csv")), ("files", ("Q1.csv", Q[1].encode(), "text/csv"))])
    assert r.status_code == 200, r.text[:400]
    for q in (2, 3, 4):
        out = base._import(client, one_by_one, [(f"Q{q}.csv", Q[q])], "ajouter")
        assert not out["erreurs"], out
    for mid in (together, one_by_one):
        assert [r[2:] for r in base._box(mid)] == [(4, 7), (2, 4)]
        page = client.get(f"/matches/{mid}/statistiques").text
        assert "P2 : Granville 2 buts sur la feuille de P2, 0 codé" in page, mid
        assert "P3 : Lille 1 but sur la feuille de P3, non codé" in page
        assert "P4 : Granville 1 but sur la feuille de P4, non codé" in page
        assert "P1 : " not in page.split('id="feuilleTotaux"')[1]
    # feuille du match remplacée par une feuille entière : les buts par période ne sont plus utilisés
    base._import(client, together, [("feuille.csv", base.FULL)], "remplacer")
    page = client.get(f"/matches/{together}/statistiques").text
    assert "sur la feuille de P2" not in page


def test_half_sheets_goals_compared_by_half_p3_1563():
    """P3-1563 : même comparaison pour des feuilles de mi-temps (« MT1.csv » + « MT2.csv ») : MT1 = P1–P2, MT2 = P3–P4."""
    halves = {1: {"A": 3, "B": 1}, 2: {"A": 1, "B": 1}}
    msgs = box_score.period_goal_checks(halves, _events((1, "A"), (2, "B")), NAMES, halves=True)
    assert msgs == ["MT1 : Granville 3 buts sur la feuille de MT1, 1 codé (feuille de la mi-temps comparée aux buts codés de cette mi-temps).",
                    "MT2 : Granville 1 but sur la feuille de MT2 ; Lille 1 but sur la feuille de MT2, non codé(s) (aucune action codée "
                    "dans cette mi-temps)."]  # P3-1571 : « mi-temps », plus « période »
    assert box_score.period_goal_checks(halves, _events((1, "A"), (2, "A"), (2, "A"), (2, "B"), (3, "A"), (4, "B")), NAMES,
                                        halves=True) == []
    base = _client()
    client = base._client()
    mid = base._new(client)
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, headers={"accept": "application/json"},
                    files=[("files", ("actions.csv", ACT, "text/csv"))]
                    + [("files", (f"MT{h}.csv", base.MT[h].encode(), "text/csv")) for h in (1, 2)])
    assert r.status_code == 200, r.text[:400]
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "MT1 : Granville 3 buts sur la feuille de MT1, 1 codé" in page, page.split('id="feuilleTotaux"')[-1][:1500]
    assert "MT2 : Granville 1 but sur la feuille de MT2 ; Lille 1 but sur la feuille de MT2, non codé(s)" in page
