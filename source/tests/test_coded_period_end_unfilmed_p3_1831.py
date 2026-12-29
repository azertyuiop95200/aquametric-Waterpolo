"""P3-1831 : « MT1 : Granville 3 buts sur la feuille de MT1, 2 codés » sans dire que la fin de MT1 n'est pas filmée (sonde 623
`sonde_deux_fichiers.py --feuilles mt-ecart` : vidéo arrêtée en P2 4:30). Maintenant la phrase le dit ; rien n'est corrigé."""
from analytics.box_score import period_goal_checks

NAMES = {"A": "Granville", "B": "Lille"}
EVENTS = [{"type": "tir", "issue": "but", "equipe": "A", "periode": 1},
          {"type": "tir", "issue": "but", "equipe": "B", "periode": 2},
          {"type": "tir", "issue": "but", "equipe": "A", "periode": 2}]
HALVES = {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}
END = {"period": 2, "clock": 270, "second": 179.8, "later_periods": [3, 4]}


def test_half_with_stop_says_end_not_filmed():
    out = period_goal_checks(HALVES, EVENTS, NAMES, halves=True, video_end=END)
    assert out[0] == ("MT1 : Granville 3 buts sur la feuille de MT1, 2 codés (feuille de la mi-temps comparée aux buts codés de cette "
                      "mi-temps ; fin de MT1 non filmée (vidéo arrêtée en P2 4:30) : des buts marqués ensuite peuvent manquer au codage).")


def test_quarter_and_pending_captures_and_team_table():
    per = {1: {"A": 1, "B": 0}, 2: {"A": 2, "B": 1}}
    out = period_goal_checks(per, EVENTS, NAMES, video_end=dict(END, uncaptured_parts=[3]), doc="tableau")
    assert out[0].endswith("(tableau de la période comparé aux buts codés de cette période ; fin de P2 pas encore mesurée (captures "
                           "arrêtées en P2 4:30, partie 3 du lien pas encore capturée) : des buts marqués ensuite peuvent ne pas "
                           "encore avoir été vus).")


def test_unchanged_without_stop_in_period_or_with_fewer_goals_on_sheet():
    plain = ("MT1 : Granville 3 buts sur la feuille de MT1, 2 codés (feuille de la mi-temps comparée aux buts codés de cette "
             "mi-temps).")
    assert period_goal_checks(HALVES, EVENTS, NAMES, halves=True)[0] == plain
    assert period_goal_checks(HALVES, EVENTS, NAMES, halves=True, video_end=dict(END, clock=0))[0] == plain  # période finie
    assert period_goal_checks(HALVES, EVENTS, NAMES, halves=True,
                              video_end=dict(END, period=3, later_periods=[4]))[0] == plain  # arrêt dans une autre mi-temps
    fewer = period_goal_checks({1: {"A": 1, "B": 1}, 2: {"A": 0, "B": 0}}, EVENTS, NAMES, halves=True, video_end=END)
    assert "non filmée" not in fewer[0]  # feuille en dessous du codage : un but non filmé ne l'explique pas
