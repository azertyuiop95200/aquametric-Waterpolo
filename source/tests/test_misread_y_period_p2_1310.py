"""P2-1310 : « Q2 » lu « Y2 » juste devant le chrono (sonde bandeau à écusson, P2-1305)."""
from services.scoreboard_ocr import parse_scoreboard_text


def test_y2_before_clock_is_period_two_and_not_a_score_number():
    r = parse_scoreboard_text("3-1 Y2 5:09")
    assert r["period"] == 2
    assert r["numbers"] == [3, 1]
    assert (r["home_score"], r["away_score"]) == (3, 1)
    assert r["clock_seconds"] == 309


def test_y_with_known_team_banner_and_other_periods():
    r = parse_scoreboard_text("GRA 3 - 1 LIL Y2 2:09")
    assert (r["period"], r["numbers"]) == (2, [3, 1])
    assert parse_scoreboard_text("2-2 Y4 0:45")["period"] == 4


def test_y_never_read_inside_a_word_or_when_a_real_label_exists():
    # Lettre Y au bout d'un mot : rien deviné.
    assert parse_scoreboard_text("TROY2 5:09 3-1")["period"] is None
    # Vrai libellé de période présent : le « Y2 » n'est pas réinterprété.
    r = parse_scoreboard_text("3-1 Q3 Y2 5:09")
    assert r["period"] == 3
    # Deux candidats : ambigu, rien changé.
    assert parse_scoreboard_text("3-1 Y3 5:09 Y4 4:00")["period"] is None
    # Pas de chrono juste après : rien changé.
    assert parse_scoreboard_text("3-1 Y2")["period"] is None
