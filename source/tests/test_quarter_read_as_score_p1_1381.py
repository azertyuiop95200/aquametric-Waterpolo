"""P1-1381 : « 2Q » lu « 20 » juste devant le chrono, sans période lue (Tesseract, bandeau clair à petites lettres
« GRA 2 : 1 LIL 2Q 5:42 », 11 px CRF 44) : « GRA 2 Lees (TL 20 5:42 » devenait le score 2–20. Aucun score désormais
(le vrai second nombre est perdu : rien deviné) ; un vrai score à 20 buts ou une période lue restent lus."""
from services.scoreboard_ocr import parse_scoreboard_text


def _score(text):
    r = parse_scoreboard_text(text)
    return r["home_score"], r["away_score"]


def test_misread_quarter_before_clock_is_not_a_score():
    assert _score("GRA 2 Lees (TL 20 5:42") == (None, None)
    assert _score("GRA 2 LIL 20 5:42") == (None, None)
    assert _score("2 20 5:42") == (None, None)
    assert _score("GRA 3 LIL 30 4:10") == (None, None)
    assert _score("GRA 1 LIL 40 (2:05") == (None, None)
    # le chrono reste lu
    assert parse_scoreboard_text("GRA 2 LIL 20 5:42")["clock_seconds"] == 342


def test_real_scores_and_read_periods_unchanged():
    assert _score("GRA 2 - 1 LIL 20 5:42") == (2, 1)        # score à tiret ailleurs : « 20 » ignoré comme avant
    assert _score("HOME 12 AWAY 20 5:42") == (12, 20)        # score élevé plausible : gardé
    assert _score("GRA 2 LIL 10 5:42") == (2, 10)            # « 10 » n'est pas « 1Q » ici (score courant)
    assert _score("GRA 2 LIL 1 2Q 5:42") == (2, 1)
    assert parse_scoreboard_text("GRA 2 LIL 1 2Q 5:42")["period"] == 2
    assert _score("5:42 GRA 2 LIL 20") == (2, 20)            # « 20 » pas devant le chrono


def test_with_known_team_names():
    from services import scoreboard_ocr as so
    with so.known_team_names("Granville", "Lille"):
        assert _score("GRA 2 LIL 20 5:42") == (None, None)
        assert _score("GRA 2 Lees (TL 20 5:42") == (None, None)
        assert _score("GRA 2 LIL 1 2Q 5:42") == (2, 1)
