"""P2-2561 : fin de Q2 non filmée (durée de période non réglée), Q3 lue dès 7:00, score changé entre les deux (sonde 696,
`sonde_deux_fichiers.py --trois`) : le rapport statistique et le contrôle du score disaient « 1 but marqué pendant un
morceau absent de la vidéo (Q2 4:30 → fin de Q2) », alors que le but a pu être marqué au début de Q3 (la page résultat
le disait déjà : « et début de Q3 si les périodes durent plus de 7:00 »)."""
from analytics.app_bridge import unfilmed_goal_pieces
from analytics.cli import filmed_gaps
from analytics.report import _gap_span
from services.analysis_diagnostics import analysis_diagnostics


def _obs(second, home, away, period, clock):
    return {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": .93}


def _rows(q3_start):
    q2 = [_obs(100.0 + k * 6.0, 2, 1, 2, 330 - k * 6) for k in range(11)]  # Q2 5:30 → 4:30, jusqu'à 160 s
    q3 = [_obs(163.2 + k * 6.0, 3, 1, 3, q3_start - k * 6) for k in range(8)]
    return q2 + q3


def _diag(q3_start):
    return analysis_diagnostics({"observations": _rows(q3_start), "candidates": [], "summary": {}}, [])


def test_next_period_start_maybe_missing_said():
    diag = _diag(420)
    gaps = [g for g in diag["unfilmed_gaps"] if g.get("kind") == "period_end"]
    assert len(gaps) == 1 and gaps[0]["clock_next_read"] == 420
    holes = filmed_gaps(diag["unfilmed_gaps"], [{"periode": 2}, {"periode": 3}], 480)
    assert len(holes) == 1 and holes[0]["debut_suivant_si"] == 423
    assert _gap_span(holes[0]) == "P2 4:30 → fin de P2 (et début de P3 si les périodes durent plus de 7:03)"
    pieces = unfilmed_goal_pieces(diag)
    assert pieces[0]["label"] == "Q2 4:30 → fin de Q2 (et début de Q3 si les périodes durent plus de 7:03)"


def test_full_length_next_period_unchanged():
    diag = _diag(479)
    holes = filmed_gaps(diag["unfilmed_gaps"], [{"periode": 2}, {"periode": 3}], 480)
    assert len(holes) == 1 and "debut_suivant_si" not in holes[0]
    assert _gap_span(holes[0]) == "P2 4:30 → fin de P2"
    assert unfilmed_goal_pieces(diag)[0]["label"] == "Q2 4:30 → fin de Q2"


def test_quiet_gap_not_tagged():
    """Score inchangé : le début de Q3 supposé absent est un morceau à part (``assumed_period_starts``), jamais redit."""
    rows = [dict(o, home_score=2) if o["period"] == 3 else o for o in _rows(420)]
    rows = [dict(o, home_score=2) for o in rows]
    diag = analysis_diagnostics({"observations": rows, "candidates": [], "summary": {}}, [])
    quiet = filmed_gaps(diag["unfilmed_gaps"], [{"periode": 2}, {"periode": 3}], 480, quiet=True)
    assert quiet and all("debut_suivant_si" not in g for g in quiet)
