"""P1-2300 : fichier 1 sans tableau lisible (filmé des tribunes, Q1 + Q2), puis une partie avec bandeau (Q3) : la première
lecture du tableau (Q3 7:58) arrive à 209 s de la vidéo. Le rapport disait « Périodes Q1, Q2 absentes de la vidéo » alors
que la vidéo d'avant peut les montrer (les buts codés y renvoient)."""
from services.analysis_diagnostics import analysis_diagnostics, video_start_unread_lead


def _obs(second, home, away, period, clock):
    m, s = divmod(clock, 60)
    return {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": .93, "raw_text": f"GRANVILLE {home} - {away} LILLE Q{period} {m}:{s:02d}"}


def _late_q3():
    return [_obs(209.2 + k * 3, 2, 1, 3, 478 - k * 3) for k in range(8)]


def test_late_first_reading_says_unread_not_absent():
    rows = _late_q3()
    lead = video_start_unread_lead(rows, 480)
    assert lead and lead["period"] == 3 and lead["lead_s"] > 60
    diag = analysis_diagnostics({"observations": rows, "candidates": [], "summary": {}}, [], period_s=480)
    assert "absentes de la vidéo" not in diag["message"]
    assert "Périodes Q1, Q2 jamais lues au tableau de score : 3:29 de vidéo avant la première lecture (Q3 7:58" in diag["message"]
    assert "ces périodes peuvent y être filmées" in diag["message"]
    assert diag["unread_periods"] == [1, 2] and diag["missing_periods"] == [1, 2]


def test_video_starting_with_the_period_keeps_absent():
    # Vidéo commencée au début de Q3 (première lecture à 2 s, Q3 7:58) : Q1, Q2 restent absentes de la vidéo.
    rows = [_obs(2 + k * 3, 2, 1, 3, 478 - k * 3) for k in range(8)]
    assert video_start_unread_lead(rows, 480) is None
    assert "Périodes Q1, Q2 absentes de la vidéo" in analysis_diagnostics({"observations": rows, "candidates": []}, [],
                                                                         period_s=480)["message"]
    # Première lecture à 40 s alors que 50 s de Q3 sont déjà jouées : jeu écoulé, rien d'inexpliqué.
    late_clock = [_obs(40 + k * 3, 2, 1, 3, 430 - k * 3) for k in range(8)]
    assert video_start_unread_lead(late_clock, 480) is None


def test_truncated_clock_gives_a_bound():
    # Chrono tronqué par le bord du bandeau (« Q3 7:5 », clock_seconds absent) : au moins 7:50, donc au plus 10 s jouées.
    rows = [dict(_obs(209.2 + k * 3, 2, 1, 3, 478), clock_seconds=None, raw_text="GRANVILLE 2 - 1 LILLE Q3 7:5")
            for k in range(8)]
    lead = video_start_unread_lead(rows, 480)
    assert lead and lead["clock"] is None
    msg = analysis_diagnostics({"observations": rows, "candidates": []}, [], period_s=480)["message"]
    assert "Périodes Q1, Q2 jamais lues au tableau de score : 3:29 de vidéo avant la première lecture (Q3 à 209,2 s)" in msg
    # Aucun chrono du tout : rien n'est affirmé de plus (absentes, comme avant).
    bare = [dict(r, raw_text="GRANVILLE 2 - 1 LILLE Q3") for r in rows]
    assert video_start_unread_lead(bare, 480) is None
