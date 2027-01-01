"""P2-2550 : vidéo assemblée de deux fichiers importés (« Match.mp4 » 210 s, Q1 + Q2 ; « Q3.mp4 » ajouté à la fin) : le
morceau absent « fin de Q2 : dernier chrono lu 6:31 à 208,7 s, puis Q3 dès 211,9 s de la vidéo » est le passage du
fichier 1 au fichier 2 (sonde 695, `sonde_un_fichier_pause.py --reimport-after-parts`) ; le diagnostic ne le disait pas."""
from services.analysis_diagnostics import analysis_diagnostics, file_switch_between

PARTS = [{"index": 1, "name": "Match.mp4", "offset": 0.0, "duration": 210.0},
         {"index": 2, "name": "Q3.mp4", "offset": 210.0, "duration": 60.0}]


def _obs(second, home, away, period, clock):
    m, s = divmod(clock, 60)
    return {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": .93, "raw_text": f"GRANVILLE {home} - {away} LILLE Q{period} {m}:{s:02d}"}


def _rows():
    q2 = [_obs(150.0 + k * 6.4, 1, 0, 2, 450 - k * 6) for k in range(10)]  # Q2 7:30 → 6:36, jusqu'à 207,6 s
    q3 = [_obs(211.9 + k * 6.4, 1, 0, 3, 478 - k * 6) for k in range(9)]
    return q2 + q3


def _gap(diag):
    gaps = list(diag["unfilmed_gaps"])
    assert len(gaps) == 1
    return gaps[0]


def test_gap_at_file_switch_named():
    diag = analysis_diagnostics({"observations": _rows(), "candidates": [], "summary": {}}, [], period_s=480,
                                file_parts=PARTS)
    g = _gap(diag)
    assert g["file_switch"] == {"from": 1, "to": 2, "name": "Q3.mp4", "offset": 210.0}
    assert ("puis Q3 lu 7:58 dès 211,9 s de la vidéo (période réglée à 8:00 ; au passage du fichier 1 au fichier 2 « Q3.mp4 », "
            "qui commence à 210,0 s de la vidéo assemblée), au moins") in g["label"]
    assert g["label"].endswith("s de jeu absentes")


def test_single_file_or_boundary_elsewhere_unchanged():
    plain = _gap(analysis_diagnostics({"observations": _rows(), "candidates": [], "summary": {}}, [], period_s=480))
    assert "file_switch" not in plain and "fichier" not in plain["label"]
    other = [{"index": 1, "name": "a.mp4", "offset": 0.0, "duration": 100.0},
             {"index": 2, "name": "b.mp4", "offset": 100.0, "duration": 170.0}]
    g = _gap(analysis_diagnostics({"observations": _rows(), "candidates": [], "summary": {}}, [], period_s=480,
                                  file_parts=other))
    assert "file_switch" not in g and "fichier" not in g["label"]
    assert file_switch_between(None, 3, PARTS) is None
    assert file_switch_between(200, 215, PARTS[:1]) is None


def test_stats_report_gap_names_file_switch():
    """Rapport statistique (bandeau « Morceau du match absent de la vidéo », contrôles) : même précision."""
    from analytics.cli import filmed_gaps
    from analytics.report import _gap_span
    diag = analysis_diagnostics({"observations": _rows(), "candidates": [], "summary": {}}, [], period_s=480,
                                file_parts=PARTS)
    rows = [{"periode": 2}, {"periode": 3}]
    gaps = filmed_gaps(diag["unfilmed_gaps"], rows, 480, quiet=True)
    assert len(gaps) == 1 and gaps[0]["passage_fichiers"]["to"] == 2
    assert _gap_span(gaps[0]) == "P2 6:36 → P3 7:58, au passage du fichier 1 au fichier 2 « Q3.mp4 »"
    plain = analysis_diagnostics({"observations": _rows(), "candidates": [], "summary": {}}, [], period_s=480)
    assert "fichier" not in _gap_span(filmed_gaps(plain["unfilmed_gaps"], rows, 480, quiet=True)[0])
