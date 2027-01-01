"""P2-2551 : deux fichiers importés (« Q1.mp4 » 90 s, « Q2.mp4 » ouvert en Q2 5:56), durée de période non réglée : le
diagnostic disait « Début de Q2 peut-être absent de la vidéo : Q1 lue jusqu'à sa fin, puis Q2 lue dès 5:56 (saut de la
vidéo) » — c'est le passage du fichier 1 au fichier 2 (sonde 695, `sonde_deux_fichiers.py --lille-goal-unfilmed`)."""
from services.analysis_diagnostics import analysis_diagnostics

PARTS = [{"index": 1, "name": "Q1.mp4", "offset": 0.0, "duration": 90.0},
         {"index": 2, "name": "Q2.mp4", "offset": 90.0, "duration": 90.0}]


def _obs(second, home, away, period, clock):
    m, s = divmod(clock, 60)
    return {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": .93, "raw_text": f"GRANVILLE {home} - {away} LILLE Q{period} {m}:{s:02d}"}


def _rows():
    q1 = [_obs(k * 12.85, 1 if k >= 3 else 0, 0, 1, max(0, 90 - round(k * 12.85))) for k in range(8)]
    q1.append(_obs(89.9, 1, 0, 1, 0))
    q2 = [_obs(93.1 + k * 6.4, 1, 1, 2, 356 - k * 6) for k in range(12)]
    return q1 + q2


def test_jump_named_file_switch():
    msg = analysis_diagnostics({"observations": _rows(), "candidates": [], "summary": {}}, [], period_s=None,
                               file_parts=PARTS)["message"]
    assert ("Début de Q2 peut-être absent de la vidéo : Q1 lue jusqu'à sa fin, puis Q2 lue dès 5:56 (passage du fichier 1 "
            "au fichier 2 « Q2.mp4 »)") in msg
    assert "saut de la vidéo" not in msg


def test_single_file_keeps_jump():
    msg = analysis_diagnostics({"observations": _rows(), "candidates": [], "summary": {}}, [], period_s=None)["message"]
    assert "puis Q2 lue dès 5:56 (saut de la vidéo)" in msg
    other = [{"index": 1, "name": "a.mp4", "offset": 0.0, "duration": 40.0},
             {"index": 2, "name": "b.mp4", "offset": 40.0, "duration": 140.0}]
    assert "(saut de la vidéo)" in analysis_diagnostics({"observations": _rows(), "candidates": [], "summary": {}}, [],
                                                        period_s=None, file_parts=other)["message"]


def test_score_check_piece_names_file_switch_p2_2554():
    """P2-2554 : contrôle du score (page Statistiques) « morceau absent de la vidéo (début de Q2 (si les périodes durent
    8:00) → Q2 5:56, score lu 1–0 avant, 1–1 après) » : le passage du fichier 1 au fichier 2 est dit."""
    from analytics.app_bridge import unfilmed_goal_pieces
    diag = analysis_diagnostics({"observations": _rows(), "candidates": [], "summary": {}}, [], period_s=None,
                                file_parts=PARTS)
    assert diag["assumed_period_starts"][0]["file_switch"]["to"] == 2
    label = unfilmed_goal_pieces(diag)[0]["label"]
    assert label == "début de Q2 (si les périodes durent 8:00) → Q2 5:56, au passage du fichier 1 au fichier 2 « Q2.mp4 »"
    plain = analysis_diagnostics({"observations": _rows(), "candidates": [], "summary": {}}, [], period_s=None)
    assert unfilmed_goal_pieces(plain)[0]["label"] == "début de Q2 (si les périodes durent 8:00) → Q2 5:56"
