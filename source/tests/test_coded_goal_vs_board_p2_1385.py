"""P2-1385 : chaque but codé (instant vidéo connu) comparé au score lu au tableau autour de cet instant."""
from analytics.app_bridge import coding_summary
from analytics.scoreboard_clock import coded_goals_vs_board

from tests.test_match_stats import client  # noqa: F401  (fixture)

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(changes, end=300, step=6, conf=.9):
    """Lectures du score toutes les ``step`` s ; ``changes`` : [(instant, (gauche, droite))] à partir de 2–1."""
    out, score = [], (2, 1)
    for t in range(0, end, step):
        for at, new in changes:
            if t >= at:
                score = new
        out.append({"second": float(t), "home_score": score[0], "away_score": score[1], "ocr_confidence": conf,
                    "period": 2, "clock_seconds": max(0, 420 - t)})
    return out


def _goal(video, team="A", periode=2, chrono=300):
    return {"type": "tir", "issue": "but", "situation": "jeu_place", "equipe": team, "periode": periode,
            "chrono": chrono, "video_s": video}


OBS = _obs([(31, (3, 1)), (61, (3, 2))])


def test_goal_coded_where_the_board_never_changes_is_flagged():
    msgs = coded_goals_vs_board([_goal(30), _goal(62, "B"), _goal(180)], OBS, NAMES)
    assert len(msgs) == 1
    assert msgs[0].startswith("Granville but codé P2 05:00 à 180 s de vidéo ; le tableau lu affiche 3–2 sans changement")
    assert "à vérifier" in msgs[0]


def test_goals_matching_a_board_change_or_coded_late_are_not_flagged():
    # but codé 15 s après l'affichage au tableau, ou juste avant : rien (marge de 20 s)
    assert coded_goals_vs_board([_goal(30), _goal(46), _goal(50, "B"), _goal(75, "B")], OBS, NAMES) == []


def test_nothing_is_asserted_without_reliable_readings_around():
    assert coded_goals_vs_board([_goal(180)], _obs([], conf=.5), NAMES) == []  # lectures peu sûres
    sparse = [o for o in OBS if not 85 <= o["second"] <= 165]
    assert coded_goals_vs_board([_goal(180)], sparse, NAMES) == []  # aucune lecture de 20 à 90 s avant
    replays = [dict(o, is_replay=True) if o["second"] > 150 else o for o in OBS]
    assert coded_goals_vs_board([_goal(180)], replays, NAMES) == []
    # une lecture différente entre les deux (score lu à 3–3 un instant) : rien n'est affirmé
    odd = [dict(o, away_score=3) if o["second"] == 180 else o for o in OBS]
    assert coded_goals_vs_board([_goal(180)], odd, NAMES) == []
    # sans instant vidéo, tir manqué, tir au but : jamais contrôlés
    assert coded_goals_vs_board([_goal(None), dict(_goal(180), issue="arret"),
                                 dict(_goal(180), situation="tirs_au_but")], OBS, NAMES) == []


def test_most_goals_off_the_board_is_said_once():
    goals = [_goal(t) for t in (120, 150, 180, 210)] + [_goal(30)]
    msgs = coded_goals_vs_board(goals, _obs([(31, (3, 1)), (61, (3, 2))], end=320), NAMES)
    assert msgs == ["4 des 5 buts codés contrôlés tombent à un instant vidéo où le tableau lu ne change pas (même score "
                    "lu de 20 à 90 s avant et après) — vidéo du codage décalée ou autre fichier vidéo : synchronisation "
                    "à vérifier."]


def test_result_page_coherence_includes_the_goal_check():
    csv = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
           "2,6:29,A,4,tir,but,30\n2,5:59,B,7,tir,but,62\n2,4:00,A,5,tir,but,180\n")
    summary = coding_summary(csv, names=NAMES, readings=OBS)
    assert any("Granville but codé P2 04:00 à 180 s de vidéo" in m for m in summary["coherence"])
    assert not any("but codé" in m for m in coding_summary(csv, names=NAMES, readings=[])["coherence"])


def test_stats_report_shows_the_goal_check(client, monkeypatch):  # noqa: F811
    import match_stats_routes
    csv = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
           "2,6:29,A,4,tir,but,30\n2,5:59,B,7,tir,but,62\n2,4:00,A,5,tir,but,180\n")
    r = client.post("/matches/1/codage/import", files=[("files", ("c.csv", csv.encode(), "text/csv"))],
                    data={"mode": "remplacer"}, headers={"accept": "application/json"})
    assert r.status_code == 200
    monkeypatch.setattr(match_stats_routes, "_scoreboard_readings", lambda db, match: OBS)
    page = client.get("/matches/1/statistiques").text
    assert 'id="goalBoardCheck"' in page and "Granville but codé P2 04:00 à 180 s de vidéo" in page
    monkeypatch.setattr(match_stats_routes, "_scoreboard_readings", lambda db, match: [])
    assert 'id="goalBoardCheck"' not in client.get("/matches/1/statistiques").text
