"""P3-2131 (sonde 653 : `sonde_youtube_capture.py --duree 7 --parties 2 --lille-saut --sans-but-lille --feuilles mt-ecart --xml
--vitesse 1`) : le changement 1–0 → 1–1 lu juste avant le but de Lille codé P2 0:50 (P3-2051) enjambe un morceau absent de la
vidéo (partie 1 capturée jusqu'à P1 0:40, partie 2 lue dès P2 1:30) ; le contrôle disait « sans doute ce but, marqué plus
tôt » sans dire que ce passage n'est pas filmé (le déroulé, lui, le disait)."""
from analytics.scoreboard_clock import coded_goals_vs_board

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, home, away, period=None, clock=None):
    o = {"second": float(second), "home_score": home, "away_score": away, "ocr_confidence": .9}
    if period is not None:
        o.update(period=period, clock_seconds=int(clock))
    return o


def _clocked():
    obs = [_obs(s, 0 if s < 31 else 1, 0, 1, 90 - s) for s in range(0, 50, 4)] + [_obs(49.8, 1, 0, 1, 40)]
    obs += [_obs(s, 1, 1, 2, 90 - (s - 90)) for s in range(90, 181, 4)]
    return obs


GRANVILLE = {"type": "tir", "issue": "but", "equipe": "A", "periode": 1, "chrono": 60, "video_s": 30}
LILLE = {"type": "tir", "issue": "but", "equipe": "B", "periode": 2, "chrono": 50, "video_s": 130}


def test_change_across_unfilmed_piece_is_said():
    out = coded_goals_vs_board([GRANVILLE, LILLE], _clocked(), NAMES, period_s=420)
    assert len(out) == 1, out
    msg = out[0]
    assert msg.startswith("Lille but codé P2 0:50"), msg
    assert "entre 49,8 s et 90 s de vidéo, à un saut de la vidéo (P1 0:40 puis P2 1:30 en 40,2 s de vidéo : fin de P1 et " \
           "début de P2 non filmés (au moins 330 s de jeu, périodes de 7:00))" in msg, msg
    assert "marqué pendant ce morceau absent de la vidéo, où il ne se voit pas, et codé après le saut — chrono et instant " \
           "vidéo codés à vérifier." in msg, msg
    assert "marqué plus tôt" not in msg


def test_no_jump_keeps_p3_2051_message():
    obs = [_obs(s, 0 if s < 31 else 1, 0, 1, 180 - s) for s in range(0, 50, 4)] + [_obs(49.8, 1, 0, 1, 130)]
    obs += [_obs(s, 1, 1, 1, 180 - s) for s in range(90, 181, 4)]  # même période, chrono continu : vidéo continue
    out = coded_goals_vs_board([GRANVILLE, dict(LILLE, periode=1)], obs, NAMES, period_s=420)
    assert len(out) == 1 and "marqué plus tôt" in out[0] and "saut" not in out[0], out


def test_jump_text_counts_both_ends_p3_2132():
    """P3-2132 : « début de P2 non filmé (environ 290 s) » taisait la fin de P1 (0:40) et comptait les 40 s de vidéo comme
    du jeu de P2 : 0:40 + 5:30 − 40,2 s ≈ 330 s, au moins."""
    from analytics.scoreboard_clock import video_jump_between
    text = video_jump_between(_clocked(), 49.8, 90, period_s=420)
    assert text == ("P1 0:40 puis P2 1:30 en 40,2 s de vidéo : fin de P1 et début de P2 non filmés (au moins 330 s de jeu, "
                    "périodes de 7:00)"), text
    obs = [_obs(s, 0, 0, 1, 10 - s) for s in range(0, 10, 2)] + [_obs(10, 0, 0, 1, 0)]
    obs += [_obs(13 + s, 0, 0, 2, 356 - s) for s in range(0, 20, 2)]  # P1 0:00 puis P2 5:56 : inchangé (P2-1528)
    assert "début de P2 non filmé (environ 61 s de jeu" in video_jump_between(obs, 10, 13, period_s=420)


def test_score_flow_hole_says_lower_bound_p3_2133():
    """P3-2133 (sonde 653 : 2ᵉ fichier commencé à P2 5:00, première lecture P2 4:56 à 3,2 s) : le déroulé disait « hors 2:04
    non filmées où le score a changé » alors que la vidéo a avancé entre les deux lectures (points clés : « dont au moins
    2:01 non filmées »)."""
    from analytics.report import score_flow_html
    S = {"noms": {"A": "Granville", "B": "Lille"},
         "deroule_score": {"changements_en_tete": 0, "egalisations": 1, "ecart_max": {"A": 1, "B": 0},
                           "temps": {"A": 80, "B": 0, "egalite": 96, "total": 176, "non_filme": 124},
                           "trous_non_filmes": [{"debut": 420, "fin": 544, "buts": 1, "periode": 2, "chrono_avant": 300,
                                                 "chrono_apres": 176, "non_filme_min": 120.8}]}}
    html = score_flow_html(S)
    assert "hors 2:04 de jeu au chrono, dont au moins 2:01 non filmées, où le score a changé (" in html, html
    S["deroule_score"]["trous_non_filmes"][0].pop("non_filme_min")
    assert "hors 2:04 non filmées où le score a changé (" in score_flow_html(S)


def test_not_said_twice_with_board_check_p3_2135():
    """P3-2135 (sonde 653 : `--duree 7 --parties 2 --lille-saut --tableaux ecart --feuilles juste --avant-capture --xml`) :
    partie 2 lue dès 90 s déjà à 1–1 : le contrôle P2-2041 (but lu sans but codé, à un saut, « sans doute ce but, codé après le
    saut ») et P3-2131 disaient la même chose deux fois."""
    from analytics.scoreboard_clock import board_goals_messages
    obs = [_obs(s, 0 if s < 31 else 1, 0, 1, 90 - s) for s in range(0, 90, 4)] + [_obs(89.8, 1, 0, 1, 0)]
    obs += [_obs(s, 1, 1, 2, 90 - (s - 90)) for s in range(90, 181, 4)]
    goals = [GRANVILLE, LILLE]
    board = board_goals_messages(goals, obs, NAMES, period_s=420)
    coded = coded_goals_vs_board(goals, obs, NAMES, period_s=420)
    both = board + coded
    assert sum("codé après le saut" in m for m in both) == 1, both
    assert any("le but de Lille codé P2 0:50" in m for m in board), board
    # partie 1 arrêtée avant sa fin (cas P3-2131) : le message du contrôle des buts codés reste
    assert len(coded_goals_vs_board(goals, _clocked(), NAMES, period_s=420)) == 1
