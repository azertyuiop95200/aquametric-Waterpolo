"""P3-2100 (lacune 648 (1)) : lien YouTube ouvert à un curseur COURT (&t=30s) alors que la vidéo du lien commence déjà à
Q1 1:30 : la page résultat disait « début de Q1 pas encore capturé (6:30 de jeu …) … recapturer le lien depuis 0:00 pour le
mesurer », alors que 30 s de vidéo avant le curseur contiennent au plus 30 s de jeu : au moins 6:00 (si 8:00), 1:00 de façon
sûre (aucune période ne dure moins de 3:00), ne sont pas dans le lien. Curseur long (7:45, P2-1920) : inchangé."""
from services.analysis_diagnostics import analysis_diagnostics


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


OBS = [_obs(30 + s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 80, 4)]


def test_short_cursor_says_most_of_the_start_is_not_in_the_link():
    d = analysis_diagnostics({"observations": OBS}, [], capture_start={"second": 30.0, "part": None})
    assert "début de Q1 absent de la capture (6:30 de jeu si les périodes durent 8:00" in d["message"]
    assert ("recapturer le lien depuis 0:00 pour le mesurer ; ces 0:30 de vidéo avant le curseur contiennent au plus 0:30 "
            "de jeu : au moins 1:00 (6:00 si les périodes durent 8:00) de ce début de Q1 ne sont pas dans le lien (non "
            "filmées, aucune recapture ne les montrera) ; aucune action") in d["message"]


def test_assumed_length_in_brackets_p3_2622():
    """P3-2622 : sans borne sûre (curseur plus long que le minimum sûr), la durée supposée est entre parenthèses aussi."""
    obs = [_obs(100 + s, 1, 150 - s, 0, 0) for s in range(0, 80, 4)]
    d = analysis_diagnostics({"observations": obs}, [], capture_start={"second": 100.0, "part": None})
    assert "de jeu : 3:50 (si les périodes durent 8:00) de ce début de Q1 ne sont pas dans le lien" in d["message"]


def test_set_length_and_part():
    d = analysis_diagnostics({"observations": OBS}, [], period_s=420, capture_start={"second": 30.0, "part": 2})
    assert ("au moins 5:00 de ce début de Q1 ne sont pas dans la partie 2 du lien (non filmées, aucune recapture ne les "
            "montrera)") in d["message"]


def test_long_cursor_unchanged():
    obs = [_obs(465 + s, 1, 90 - s, 0, 0) for s in range(0, 80, 4)]
    d = analysis_diagnostics({"observations": obs}, [], capture_start={"second": 465.0, "part": None})
    assert "pas encore capturé (6:30" in d["message"] and "aucune recapture" not in d["message"]
