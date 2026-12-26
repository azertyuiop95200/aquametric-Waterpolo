"""P2-1387 : but codé pour une équipe alors que le tableau montre au même moment un but de l'autre équipe."""
from analytics.scoreboard_clock import coded_goal_team_mismatch

from tests.test_coded_goal_vs_board_p2_1385 import NAMES, OBS, _goal
from tests.test_match_stats import client  # noqa: F401  (fixture)

# OBS : 2–1 → 3–1 (gauche) à ~31 s, 3–1 → 3–2 (droite) à ~61 s


def test_goal_coded_for_the_wrong_team_is_flagged_when_sides_are_proven():
    msgs = coded_goal_team_mismatch([_goal(30, "B"), _goal(62, "B")], OBS, "left", NAMES)
    assert msgs == ["Lille but codé à 30 s de vidéo ; au même moment le tableau montre un but de Granville "
                    "(2–1 → 3–1 entre 30 s et 36 s) — équipe du but à vérifier."]
    # Granville à droite du bandeau : c'est le but de 61 s qui est le sien
    assert coded_goal_team_mismatch([_goal(30, "A"), _goal(62, "A")], OBS, "right", NAMES) == [
        "Granville but codé à 30 s de vidéo ; au même moment le tableau montre un but de Lille (2–1 → 3–1 entre 30 s et "
        "36 s) — équipe du but à vérifier."]


def test_nothing_without_proven_sides_or_when_the_other_team_goal_is_coded_too():
    assert coded_goal_team_mismatch([_goal(30, "B")], OBS, None, NAMES) == []
    assert coded_goal_team_mismatch([_goal(30, "A"), _goal(62, "B")], OBS, "left", NAMES) == []
    # deux buts codés au même passage (un par équipe) : l'autre équipe a son but codé, rien n'est dit
    assert coded_goal_team_mismatch([_goal(30, "B"), _goal(32, "A")], OBS, "left", NAMES) == []
    # but codé loin de tout passage du tableau : rien (P2-1385 s'en charge)
    assert coded_goal_team_mismatch([_goal(180, "B")], OBS, "left", NAMES) == []


def test_stats_report_shows_the_team_check(client, monkeypatch):  # noqa: F811
    import match_stats_routes
    import services.analysis_product as product
    csv = "periode,chrono,equipe,joueur,type,issue,video_s\n2,6:29,B,4,tir,but,30\n2,5:59,B,7,tir,but,62\n"
    r = client.post("/matches/1/codage/import", files=[("files", ("c.csv", csv.encode(), "text/csv"))],
                    data={"mode": "remplacer"}, headers={"accept": "application/json"})
    assert r.status_code == 200
    monkeypatch.setattr(match_stats_routes, "_scoreboard_readings", lambda db, match: OBS)
    ocr = {"left": 3, "right": 2, "second": 300.0, "left_team": "GRANVILLE", "right_team": "LILLE"}
    monkeypatch.setattr(product, "cached_snapshot", lambda db, match: {"diagnostics": {"latest_repeated_score": ocr}})
    page = client.get("/matches/1/statistiques").text
    assert 'id="goalBoardCheck"' in page and "Lille but codé à 30 s de vidéo ; au même moment le tableau montre un but de Granville" in page
    monkeypatch.setattr(product, "cached_snapshot", lambda db, match: {"diagnostics": {}})
    assert "au même moment le tableau" not in client.get("/matches/1/statistiques").text
