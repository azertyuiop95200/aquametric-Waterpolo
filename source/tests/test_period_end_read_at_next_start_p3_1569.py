"""P3-1569 : fin de période non filmée : le score lu au DÉBUT de la période suivante (chrono encore plein, deux lectures
au même score) sert au contrôle des feuilles / tableaux d'équipes par période (lacune vue au passage 591)."""
from analytics.scoreboard_clock import _period_end_scores, period_sheets_vs_board

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, period, clock, left, right):
    return {"second": second, "period": period, "clock_seconds": clock, "home_score": left, "away_score": right,
            "ocr_confidence": 0.85}


# P1 8:00 → 2:00 filmée, fin de P1 non filmée, P2 reprise à 8:00 (1–0)
OBS = [_obs(5, 1, 480, 0, 0), _obs(300, 1, 200, 1, 0), _obs(400, 1, 120, 1, 0),
       _obs(500, 2, 480, 1, 0), _obs(510, 2, 478, 1, 0), _obs(700, 2, 300, 1, 1)]


def test_end_of_p1_read_at_start_of_p2():
    ends = _period_end_scores(OBS)
    assert ends[1] == ((1, 0), 500, 480, 2)
    msgs = period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS, a_side="left", names=NAMES)
    assert msgs == ["Fin de P1 : feuille de P1 Granville 2 – 0 Lille, tableau lu au début de P2 (fin de P1 non filmée ; "
                    "P2 08:00, 500 s de vidéo) Granville 1–0 Lille — feuille ou lecture du tableau à vérifier "
                    "(rien n'est corrigé)."]
    assert period_sheets_vs_board({1: {"A": 1, "B": 0}}, OBS, a_side="left", names=NAMES) == []


def test_no_fallback_when_next_period_starts_late_or_unstable():
    late = OBS[:3] + [_obs(500, 2, 400, 1, 0), _obs(510, 2, 398, 1, 0)]  # P2 prise en cours : un but a pu être marqué
    assert 1 not in _period_end_scores(late)
    unstable = OBS[:3] + [_obs(500, 2, 480, 1, 0), _obs(510, 2, 478, 2, 0)]
    assert 1 not in _period_end_scores(unstable)
    single = OBS[:3] + [_obs(500, 2, 480, 1, 0)]
    assert 1 not in _period_end_scores(single)
    # fin de P1 filmée : la lecture de fin de période reste prioritaire
    filmed = OBS[:3] + [_obs(470, 1, 5, 1, 0), _obs(479, 1, 0, 1, 0)] + OBS[3:]
    assert _period_end_scores(filmed)[1] == ((1, 0), 479, 0)
