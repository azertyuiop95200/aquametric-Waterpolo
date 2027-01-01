"""P2-2560 : vidéo assemblée de deux fichiers importés (« Q1.mp4 » puis « Q2.mp4 » commencée à Q2 5:56), durée de période
non réglée : le début de Q2 supposé absent (``assumed_period_starts``, hypothèse 8:00) est au passage du fichier 1 au
fichier 2 ; la page Statistiques disait « début de P2 (si les périodes durent 8:00) → P2 5:56 » sans le dire (sonde 696,
`sonde_deux_fichiers.py --lille-goal-unfilmed`)."""
from analytics.cli import assumed_period_starts, filmed_gaps
from analytics.report import _gap_state_txt


def _obs(second, home, away, period, clock, fichier=None):
    o = {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
         "ocr_confidence": .93}
    if fichier:
        o.update(fichier=fichier, fichier_nom=f"Q{fichier}.mp4")
    return o


def _rows(tag):
    q1 = [_obs(k * 6.0, 1, 0, 1, 90 - k * 6, 1 if tag else None) for k in range(16)]  # Q1 1:30 → 0:00, jusqu'à 90 s
    q2 = [_obs(93.1 + k * 6.0, 1, 1, 2, 356 - k * 6, 2 if tag else None) for k in range(10)]
    return q1 + q2


CODED = [{"periode": 1}, {"periode": 2}]


def test_assumed_start_names_file_switch():
    pieces = assumed_period_starts(_rows(True), CODED, 480)
    assert len(pieces) == 1 and pieces[0]["kind"] == "period_start"
    assert pieces[0]["file_switch"] == {"from": 1, "to": 2, "name": "Q2.mp4"}
    gaps = filmed_gaps(pieces, CODED, 480)
    assert gaps[0]["passage_fichiers"]["to"] == 2
    txt = _gap_state_txt(gaps[0], "non codé")
    assert txt.startswith("début de P2 (si les périodes durent 8:00) → P2 5:56 non filmé, au passage du fichier 1 au "
                          "fichier 2 « Q2.mp4 » (")
    assert txt.endswith(", non codé)")


def test_single_file_unchanged():
    pieces = assumed_period_starts(_rows(False), CODED, 480)
    assert len(pieces) == 1 and "file_switch" not in pieces[0]
    txt = _gap_state_txt(filmed_gaps(pieces, CODED, 480)[0], "non codé")
    assert "fichier" not in txt and " → P2 5:56 non filmé (" in txt
