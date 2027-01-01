"""P3-2301 : feuille / tableau d'équipes de période qui compte moins de buts que le codage, alors que le tableau de score lu
par la vidéo montre le but codé à son instant vidéo, dans sa période : le dire (le fichier est plutôt celui à vérifier)."""
from analytics.box_score import period_goal_checks

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, home, away, period, clock):
    return {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": .93}


def _readings():
    # Q3 filmée de 209 s à 265 s : 2–1 puis 3–1 entre 233,2 s et 236,4 s (chrono qui suit la vidéo).
    out = []
    for k, t in enumerate((209.2, 213.2, 217.2, 221.2, 225.2, 229.2, 233.2, 236.4, 240.4, 244.4)):
        out.append(_obs(t, 3 if t > 234 else 2, 1, 3, int(478 - (t - 209.2))))
    return out


def _goal(team, period, chrono, video_s):
    return {"type": "tir", "issue": "but", "equipe": team, "periode": period, "chrono": chrono, "video_s": video_s}


EVENTS = [_goal("A", 1, 60, 30), _goal("B", 2, 440, 155), _goal("A", 2, 410, 185), _goal("A", 3, 450, 235),
          _goal("B", 3, 390, None)]


def test_sheet_short_of_a_goal_the_board_shows():
    sheets = {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 1}}
    out = " ".join(period_goal_checks(sheets, EVENTS, NAMES, observations=_readings(), board_side="left"))
    # P3-2675 (sonde 707) : un seul but codé de l'équipe dans la période : « montre ce but codé » (avant : « un de ces buts »)
    assert "P3 : Granville 0 but sur la feuille de P3, 1 codé (le tableau de score lu par la vidéo montre ce but codé en P3 (2–1 → 3–1 entre 233,2 s et 236,4 s de la vidéo))" in out
    # Côté du bandeau non prouvé, ou bandeau qui montre l'autre équipe : rien n'est affirmé.
    assert "montre" not in " ".join(period_goal_checks(sheets, EVENTS, NAMES, observations=_readings()))
    assert "montre" not in " ".join(period_goal_checks(sheets, EVENTS, NAMES, observations=_readings(), board_side="right"))
    assert "montre" not in " ".join(period_goal_checks(sheets, EVENTS, NAMES))


def test_compensating_halves_name_the_file_to_check():
    halves = {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}
    out = " ".join(period_goal_checks(halves, EVENTS, NAMES, halves=True, doc="tableau", observations=_readings(),
                                      board_side="left"))
    assert ("but de Granville codé P3 7:30, le plus proche du changement de mi-temps, et le tableau de score lu par la vidéo "
            "montre ce but en P3 (2–1 → 3–1 entre 233,2 s et 236,4 s de la vidéo) : c'est plutôt le tableau d'équipes qui le "
            "compte dans l'autre mi-temps") in out
    plain = " ".join(period_goal_checks(halves, EVENTS, NAMES, halves=True, doc="tableau"))
    assert "le plus proche du changement de mi-temps, à vérifier" in plain



def test_one_of_several_kept_p3_2675():
    """P3-2675 : deux buts codés de Granville en P3, un seul montré au tableau : « un de ces buts codés » gardé."""
    events = EVENTS + [_goal("A", 3, 470, 212)]
    sheets = {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 1}}
    out = " ".join(period_goal_checks(sheets, events, NAMES, observations=_readings(), board_side="left"))
    assert "montre un de ces buts codés en P3" in out
