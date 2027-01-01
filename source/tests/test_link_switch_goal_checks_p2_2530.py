"""P2-2530 (sonde 693 : `sonde_youtube_capture.py --parties 2 --xml --feuilles ecart --lille-saut`) : match YouTube en deux
liens capturés, lectures recalées sur la chronologie du match (chaque lecture porte ``partie``). Les contrôles des buts
codés avec le tableau disaient « entre 89,9 s et 90 s de vidéo, à un saut de la vidéo » : il n'y a pas une vidéo de 180 s
ni de saut dedans, c'est le passage du lien 1 au lien 2. Vidéo importée / lien unique (sans ``partie``) : inchangé."""
from analytics.scoreboard_clock import board_goals_messages, coded_goals_vs_board


def _obs(second, period, clock, home, away, part=None):
    o = {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
         "ocr_confidence": .9}
    if part is not None:
        o["partie"] = part
    return o


def _observations(parts):
    p1, p2 = (1, 2) if parts else (None, None)
    return ([_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0, p1) for s in range(0, 90, 4)] + [_obs(89.8, 1, 0, 1, 0, p1)]
            + [_obs(s, 2, 90 - (s - 90), 1, 1, p2) for s in range(90, 180, 4)])


NAMES = {"A": "Granville", "B": "Lille"}


def _goal(video, team, periode, chrono):
    return {"type": "tir", "issue": "but", "situation": "jeu_place", "equipe": team, "periode": periode,
            "chrono": chrono, "video_s": video}


def test_link_switch_named_in_board_goal_check():
    msgs = board_goals_messages([_goal(30, "A", 1, 60), _goal(130, "B", 2, 50)], _observations(True), NAMES)
    msg = next(m for m in msgs if "1–0 → 1–1" in m)
    assert ("entre 89,8 s et 90 s de la chronologie du match, au passage de la vidéo 1 à la vidéo 2 (lien suivant du "
            "match) (") in msg
    assert "saut de la vidéo" not in msg and "s de vidéo," not in msg
    assert "codé après ce passage" in msg
    # sans but codé après : branche « sinon but oublié au codage »
    plain = board_goals_messages([_goal(30, "A", 1, 60), _goal(60, "B", 1, 30), _goal(170, "A", 2, 10)],
                                 _observations(True), NAMES)
    plain = next(m for m in plain if "1–0 → 1–1" in m)
    assert "au passage de la vidéo 1 à la vidéo 2" in plain and "saut de la vidéo" not in plain


def test_imported_video_unchanged():
    msgs = board_goals_messages([_goal(30, "A", 1, 60), _goal(130, "B", 2, 50)], _observations(False), NAMES)
    msg = next(m for m in msgs if "1–0 → 1–1" in m)
    assert "s de vidéo, à un saut de la vidéo (" in msg and "codé après le saut" in msg
    assert "chronologie du match" not in msg


def test_coded_goal_check_names_link_switch():
    # P3-2131 : partie 1 capturée jusqu'à P1 0:40, partie 2 lue dès P2 1:30 déjà à 1–1 ; but de Lille codé P2 0:50
    obs = ([_obs(s, 1, 90 - s, 0 if s < 31 else 1, 0, 1) for s in range(0, 50, 4)] + [_obs(49.8, 1, 40, 1, 0, 1)]
           + [_obs(s, 2, 90 - (s - 90), 1, 1, 2) for s in range(90, 181, 4)])
    out = coded_goals_vs_board([_goal(30, "A", 1, 60), _goal(130, "B", 2, 50)], obs, NAMES, period_s=420)
    assert len(out) == 1, out
    assert ("entre 49,8 s et 90 s de la chronologie du match, au passage de la vidéo 1 à la vidéo 2 (lien suivant du "
            "match) (P1 0:40 puis P2 1:30") in out[0], out[0]
    assert "codé après ce passage — chrono" in out[0] and "saut de la vidéo" not in out[0]


def test_period_end_check_says_match_chronology():
    from analytics.scoreboard_clock import period_sheets_vs_board
    sheets = {1: {"A": 2, "B": 0}}
    with_parts = period_sheets_vs_board(sheets, _observations(True), a_side="left", names=NAMES)
    assert with_parts and "89,8 s de la chronologie du match)" in with_parts[0], with_parts
    plain = period_sheets_vs_board(sheets, _observations(False), a_side="left", names=NAMES)
    assert plain and "89,8 s de vidéo)" in plain[0], plain


def test_start_of_first_link_named():
    """P2-2531 : « Début de Q1 absent de la vidéo : première lecture du tableau Q1 1:30 à 0,0 s de la vidéo » dans un match
    en plusieurs liens → « à 0,0 s de la chronologie du match (0,0 s de la vidéo 1) » ; vidéo unique : inchangé."""
    from tests.test_link_parts_chronology_wording_p2_2520 import _auto
    from services.analysis_diagnostics import analysis_diagnostics
    msg = analysis_diagnostics(_auto(), [], team_names=("Granville", "Lille"))["message"]
    assert "première lecture du tableau Q1 1:30 à 0,0 s de la chronologie du match (0,0 s de la vidéo 1)" in msg, msg
    plain = analysis_diagnostics(_auto(False), [], team_names=("Granville", "Lille"))["message"]
    assert "première lecture du tableau Q1 1:30 à 0,0 s de la vidéo" in plain, plain


def test_score_check_reading_place_p2_2532():
    """P2-2532 : « dernier score relu au tableau à 180 s » dans un match en plusieurs liens → instant de la chronologie du
    match et de la vidéo du lien ; vidéo unique : « à 180 s » (inchangé)."""
    from tests.test_link_parts_chronology_wording_p2_2520 import _auto
    from services.analysis_diagnostics import analysis_diagnostics
    from analytics.app_bridge import score_check
    d = analysis_diagnostics(_auto(), [], team_names=("Granville", "Lille"))
    ocr = d["latest_repeated_score"]
    assert ocr["place"] == "179,9 s de la chronologie du match (89,9 s de la vidéo 2)"
    assert d["video_end_unfilmed"]["place"] == ocr["place"]
    check = score_check({"A": 1, "B": 1}, ocr)
    assert "relu au tableau à 179,9 s de la chronologie du match (89,9 s de la vidéo 2)" in check["message"], check
    plain = analysis_diagnostics(_auto(False), [], team_names=("Granville", "Lille"))
    assert "place" not in plain["latest_repeated_score"] and "place" not in plain["video_end_unfilmed"]
    assert "relu au tableau à 180 s" in score_check({"A": 1, "B": 1}, plain["latest_repeated_score"])["message"]
