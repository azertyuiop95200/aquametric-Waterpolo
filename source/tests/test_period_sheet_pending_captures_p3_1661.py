"""P3-1661 : feuilles de période + captures des liens YouTube arrêtées avant les dernières parties (``uncaptured_parts``,
P2-1612) : « P3 : Lille 1 but sur la feuille de P3, non codé(s) (aucune action codée dans cette période) » ne disait pas
que P3 n'est pas encore capturée. Désormais « P3 pas encore mesurée, captures arrêtées en P2, partie 3 du lien pas encore
capturée » — jamais « non filmée » (la suite du match est dans le lien)."""
from analytics.box_score import period_goal_checks

EVENTS = [{"periode": 1, "type": "tir", "issue": "but", "equipe": "A"},
          {"periode": 2, "type": "tir", "issue": "but", "equipe": "B"},
          {"periode": 2, "type": "tir", "issue": "but", "equipe": "A"}]
GOALS = {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 1}, 4: {"A": 0, "B": 0}}
NAMES = {"A": "Granville", "B": "Lille"}


def test_periode_pas_encore_capturee_dite():
    end = {"period": 2, "clock": 390, "second": 199.8, "later_periods": [3, 4], "uncaptured_parts": [3]}
    out = period_goal_checks(GOALS, EVENTS, NAMES, video_end=end)
    assert out == ["P3 : Lille 1 but sur la feuille de P3, non codé(s) (aucune action codée dans cette période : P3 pas "
                   "encore mesurée, captures arrêtées en P2, partie 3 du lien pas encore capturée)."], out
    out = period_goal_checks(GOALS, EVENTS, NAMES, video_end=dict(end, uncaptured_parts=[3, 4]))
    assert "parties 3, 4 du lien pas encore capturées" in out[0] and "non filmée" not in out[0], out


def test_page_statistiques_feuilles_de_periode_captures_en_attente(monkeypatch):
    """De bout en bout : ``_box_score_html`` passe la fin des captures en attente (écartée par ``_video_diag``)."""
    import match_stats_routes
    from analytics import box_score
    seen = {}
    real = box_score.period_goal_checks

    def spy(*a, **k):
        seen.setdefault("calls", []).append((a[0], k.get("video_end")))
        return real(*a, **k)

    end = {"period": 2, "clock": 390, "second": 199.8, "later_periods": [3, 4], "uncaptured_parts": [3]}
    monkeypatch.setattr(match_stats_routes, "_video_end_pending", lambda db, match: end)
    monkeypatch.setattr(match_stats_routes, "_video_diag", lambda db, match, key: None)
    monkeypatch.setattr(box_score, "period_goal_checks", spy)
    import test_period_player_sheets_added_one_by_one_p1_1090 as base
    from test_period_player_sheets_goals_by_period_p2_1562 import ACT, Q
    client = base._client()
    mid = base._new(client)
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, headers={"accept": "application/json"},
                    files=[("files", ("actions.csv", ACT, "text/csv"))]
                    + [("files", (f"Q{q}.csv", Q[q].encode(), "text/csv")) for q in Q])
    assert r.status_code == 200, r.text[:400]
    page = client.get(f"/matches/{mid}/statistiques").text
    assert any(goals and v == end for goals, v in seen["calls"]), seen
    assert ("P3 : Lille 1 but sur la feuille de P3, non codé(s) (aucune action codée dans cette période : P3 pas encore "
            "mesurée, captures arrêtées en P2, partie 3 du lien pas encore capturée).") in page
