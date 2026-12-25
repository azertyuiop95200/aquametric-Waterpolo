"""P2-1386 : but lu au tableau sans aucun but codé proche (dans la partie de la vidéo couverte par le codage)."""
from analytics.app_bridge import coding_summary
from analytics.scoreboard_clock import board_goals_messages, board_goals_without_coded_goal

from tests.test_coded_goal_vs_board_p2_1385 import NAMES, OBS, _goal, _obs
from tests.test_match_stats import client  # noqa: F401  (fixture)


def _miss(second, team="A"):
    return {"type": "tir", "issue": "arret", "situation": "jeu_place", "equipe": team, "periode": 2, "chrono": 200,
            "video_s": second}


def test_board_goal_without_coded_goal_is_located():
    # buts au tableau à ~31 s (2–1 → 3–1) et ~61 s (3–1 → 3–2) ; seul le premier est codé
    assert board_goals_without_coded_goal([_goal(30), _miss(200)], OBS) == [(60.0, 66.0, (3, 1), (3, 2))]
    msgs = board_goals_messages([_goal(30), _miss(200)], OBS, NAMES)
    assert msgs == ["But lu au tableau (3–1 → 3–2) entre 60 s et 66 s de vidéo, sans but codé à moins de 20 s — but "
                    "oublié au codage, ou instant vidéo du but codé à vérifier."]


def test_nothing_said_outside_the_coded_part_or_on_doubtful_reads():
    # codage qui s'arrête à 40 s : le but de 61 s n'est pas dans la partie codée
    assert board_goals_without_coded_goal([_goal(30), _miss(40)], OBS) == []
    # but codé 15 s après l'affichage : proche, rien
    assert board_goals_without_coded_goal([_goal(30), _goal(80, "B"), _miss(200)], OBS) == []
    # lecture isolée d'un autre score (une seule fois) : pas un but
    odd = [dict(o, away_score=2) if o["second"] == 120 else o for o in _obs([(31, (3, 1))])]
    assert board_goals_without_coded_goal([_goal(30), _miss(200)], odd) == []
    # saut de deux buts (partie absente / lecture douteuse) : rien n'est dit
    jump = _obs([(31, (3, 1)), (61, (4, 2))])
    assert board_goals_without_coded_goal([_goal(30), _miss(200)], jump) == []
    # aucun but codé avec instant vidéo : pas de base de temps, rien
    assert board_goals_without_coded_goal([_miss(10), _miss(200)], OBS) == []
    assert board_goals_without_coded_goal([_goal(30), _miss(200)], _obs([(31, (3, 1)), (61, (3, 2))], conf=.5)) == []


def test_result_page_coherence_and_stats_report(client, monkeypatch):  # noqa: F811
    csv = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
           "2,6:29,A,4,tir,but,30\n2,3:20,B,7,tir,arret,200\n")
    summary = coding_summary(csv, names=NAMES, readings=OBS)
    assert any(m.startswith("But lu au tableau (3–1 → 3–2) entre 60 s et 66 s") for m in summary["coherence"])
    import match_stats_routes
    r = client.post("/matches/1/codage/import", files=[("files", ("c.csv", csv.encode(), "text/csv"))],
                    data={"mode": "remplacer"}, headers={"accept": "application/json"})
    assert r.status_code == 200
    monkeypatch.setattr(match_stats_routes, "_scoreboard_readings", lambda db, match: OBS)
    page = client.get("/matches/1/statistiques").text
    assert 'id="goalBoardCheck"' in page and "But lu au tableau (3–1 → 3–2) entre 60 s et 66 s" in page
