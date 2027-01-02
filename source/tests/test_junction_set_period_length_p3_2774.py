"""P3-2774 (sonde 717 `sonde_youtube_capture.py --parties 2 --debut 30 --lille-saut … --duree 7`) : candidat « variation du
score » vu entre les liens 1 et 2 d'un match aux périodes RÉGLÉES à 7:00 : « le début de Q2 n'est pas filmé (une période dure au
moins 3:00) » alors que le diagnostic du même passage dit « environ 330 s de jeu, périodes de 7:00 » (et qu'une vidéo unique le
dit aussi, P2-1528). La durée réglée est maintenant passée aux candidats de jonction."""
from services.youtube_parts import junction_candidates


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "is_replay": False, "is_break": False, "is_final": False}


BEFORE = [_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 6)] + [_obs(89.9, 1, 0, 1, 0)]
AFTER = [_obs(s, 2, 90 - (s - 90), 1, 1) for s in range(90, 180, 6)]


def _texts(**kw):
    return [c["summary"] for c in junction_candidates(BEFORE, AFTER, 90.0, (1, 2), [], **kw)]


def test_set_period_length_quantifies_missing_start():
    texts = _texts(period_s=420)
    assert any("le début de Q2 n'est pas filmé (environ 330 s de jeu, périodes de 7:00)" in t for t in texts), texts
    assert not any("une période dure au moins" in t for t in texts), texts


def test_without_set_length_unchanged():
    assert any("le début de Q2 n'est pas filmé (une période dure au moins 3:00)" in t for t in _texts()), _texts()
