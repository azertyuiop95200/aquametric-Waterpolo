"""P2-1940 : « fin de MT1 non filmée (vidéo arrêtée en P2 4:30) : des buts marqués ensuite peuvent manquer au codage » alors que
le dernier score lu (2–1) atteint déjà le total de la feuille de MT1 (2–1) : cause impossible (sonde 634
`sonde_deux_fichiers.py --doublon video-reenc --feuilles mt-juste --lille-goal-unfilmed` ; le but de Lille non codé est dans le
morceau absent du début de P2, cité à part). Maintenant la fin non filmée n'est plus citée dans ce cas ; rien n'est corrigé."""
from analytics.box_score import _coded_period_end_unfilmed, _sheet_upto, period_goal_checks
from services.analysis_diagnostics import video_end_unfilmed

NAMES = {"A": "Granville", "B": "Lille"}
EVENTS = [{"type": "tir", "issue": "but", "equipe": "A", "periode": 1},
          {"type": "tir", "issue": "but", "equipe": "A", "periode": 2}]
HALVES = {1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}}
END = {"period": 2, "clock": 270, "second": 269.8, "later_periods": [3, 4]}


def test_end_not_cited_when_last_score_reaches_half_sheet():
    out = period_goal_checks(HALVES, EVENTS, NAMES, halves=True, video_end=dict(END, score=[2, 1]))
    assert out[0] == ("MT1 : Lille 1 but sur la feuille de MT1, 0 codé (feuille de la mi-temps comparée aux buts codés de cette "
                      "mi-temps).")
    # côtés inconnus : total lu (1 + 2) = total de la feuille, quel que soit l'ordre des équipes
    assert "non filmée" not in period_goal_checks(HALVES, EVENTS, NAMES, halves=True, video_end=dict(END, score=[1, 2]))[0]
    # captures du lien en attente : même raisonnement
    assert _coded_period_end_unfilmed(dict(END, score=[2, 1], uncaptured_parts=[3]), 1, True, "MT1", {"A": 2, "B": 1}) == ""


def test_end_still_cited_when_board_below_sheet_or_score_unknown():
    kept = ("MT1 : Lille 1 but sur la feuille de MT1, 0 codé (feuille de la mi-temps comparée aux buts codés de cette mi-temps ; "
            "fin de MT1 non filmée (vidéo arrêtée en P2 4:30) : des buts marqués ensuite peuvent manquer au codage).")
    assert period_goal_checks(HALVES, EVENTS, NAMES, halves=True, video_end=dict(END, score=[2, 0]))[0] == kept
    assert period_goal_checks(HALVES, EVENTS, NAMES, halves=True, video_end=END)[0] == kept  # ancien diagnostic sans score
    # quarts : cumul de P1 à P2 (3–1) au-dessus du score lu (2–1) : un but après la dernière lecture reste possible
    per = {1: {"A": 1, "B": 0}, 2: {"A": 2, "B": 1}}
    assert _sheet_upto(per, 2) == {"A": 3, "B": 1}
    assert "fin de P2 non filmée" in _coded_period_end_unfilmed(dict(END, score=[2, 1]), 2, False, "P2", _sheet_upto(per, 2))
    assert _sheet_upto({1: {"A": 1, "B": None}}, 1) is None  # valeur manquante : jamais zéro, cause gardée


def test_video_end_carries_last_score():
    rows = []
    for i, (clock, score) in enumerate([(300, (1, 1)), (290, (1, 1)), (280, (2, 1)), (270, (2, 1))]):
        rows.append({"second": 240 + i * 10, "period": 2, "clock_seconds": clock, "game_clock": f"{clock // 60}:{clock % 60:02d}",
                     "home_score": score[0], "away_score": score[1], "score_state_confirmed": True, "status": "live",
                     "confidence": 0.95})
    end = video_end_unfilmed(rows)
    assert end and end["period"] == 2 and end.get("score") == [2, 1], end
