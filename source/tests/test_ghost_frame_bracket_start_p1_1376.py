"""P1-1376 : image de transition mal compressée juste après un but (bandeau 13 px, 360p, CRF 44) relue « GRA3-1LILQ23:55 »
à 64,1 s alors que le bandeau affichait déjà 3–2 et 4:55 : cette lecture de l'ancien score bornait le début de la
fenêtre du but (« entre 64,1 s et 76,9 s ») et le but, marqué à 60 s, tombait hors de la fenêtre. Son chrono est
impossible face à ses voisines cohérentes : la fenêtre part de la lecture précédente (élargie, jamais resserrée)."""
from services.autonomous_engine import infer_candidates


def _obs(second, home, away, clock, period=2, conf=0.9):
    return {"second": second, "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": conf, "raw_text": f"GRA {home}-{away} LIL Q{period} {clock // 60}:{clock % 60:02d}"}


def _goals(rows):
    return [c for c in infer_candidates(rows, []) if c.event_type.startswith(("goal_candidate_", "score_change_window_"))]


BASE = [_obs(0.0, 2, 1, 360), _obs(12.8, 2, 1, 347), _obs(25.6, 2, 1, 334), _obs(38.5, 3, 1, 321),
        _obs(51.3, 3, 1, 300)]


def test_impossible_clock_on_last_old_score_read_widens_the_window():
    rows = BASE + [_obs(64.1, 3, 1, 235), _obs(76.9, 3, 2, 283), _obs(89.8, 3, 2, 270)]
    away = [c for c in _goals(rows) if c.evidence["side"] == "away"]
    assert len(away) == 1
    ev = away[0].evidence
    assert ev["bracket_start_second"] == 51.3 and ev["bracket_end_second"] == 76.9
    assert ev["bracket_start_widened_from"] == 64.1
    assert "64,1 s écartée" in away[0].summary
    assert away[0].event_type == "goal_candidate_away"  # même nature qu'avant : rien de plus ni de moins compté


def test_coherent_last_old_score_read_still_bounds_the_window():
    rows = BASE + [_obs(64.1, 3, 1, 296), _obs(76.9, 3, 2, 283), _obs(89.8, 3, 2, 270)]
    away = [c for c in _goals(rows) if c.evidence["side"] == "away"]
    assert len(away) == 1 and away[0].evidence["bracket_start_second"] == 64.1
    assert "bracket_start_widened_from" not in away[0].evidence


def test_incoherent_neighbours_change_nothing():
    # La lecture précédente (5:00) et la suivante (3:20) ne sont pas cohérentes entre elles (chrono mal lu, morceau coupé…) :
    # aucun jugement, fenêtre d'avant.
    rows = BASE + [_obs(64.1, 3, 1, 235), _obs(76.9, 3, 2, 200), _obs(89.8, 3, 2, 187)]
    away = [c for c in _goals(rows) if c.evidence["side"] == "away"]
    assert len(away) == 1 and away[0].evidence["bracket_start_second"] == 64.1


def test_without_clock_nothing_changes():
    rows = [dict(r, clock_seconds=None) for r in BASE + [_obs(64.1, 3, 1, 235), _obs(76.9, 3, 2, 283),
                                                       _obs(89.8, 3, 2, 270)]]
    away = [c for c in _goals(rows) if c.evidence["side"] == "away"]
    assert len(away) == 1 and away[0].evidence["bracket_start_second"] == 64.1
