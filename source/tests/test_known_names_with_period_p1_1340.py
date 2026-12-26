"""P1-1340 : avec une période lue (« 2nd », « Q2 »), les noms connus du match n'étaient jamais consultés : un nombre
parasite devant le premier nom (« 7 GRA 3 LIL 1 2nd », banc Tesseract du P1-1335) donnait un faux 7–3, et une statistique
intercalée (« CNM 4 TOL 2 GWP 3 Q2 ») un faux 4–2. Désormais la paire qui suit les deux noms connus sert de score attendu :
retenue si le seul nombre en trop est hors des noms, sinon aucun score (jamais un score fabriqué)."""
from services.scoreboard_ocr import known_team_names, parse_scoreboard_text

TEAMS = (["GRANVILLE", "GRA"], ["LILLE", "LIL"])


def _read(text, names=TEAMS):
    if names is None:
        p = parse_scoreboard_text(text)
    else:
        with known_team_names(*names):
            p = parse_scoreboard_text(text)
    return p.get("home_score"), p.get("away_score"), p.get("period"), p.get("clock_seconds")


def test_noise_before_first_known_name_with_period():
    assert _read("7 GRA 3 LIL 1 2nd") == (3, 1, 2, None)
    assert _read("7 GRA 3 LIL 1 2nd 5:09") == (3, 1, 2, 309)
    assert _read("4 GRA 3 LIL 1 Q2 5:09") == (3, 1, 2, 309)


def test_noise_after_second_score_or_centre_score_unchanged():
    assert _read("GRA 3 LIL 1 Q2 5:09 7")[:2] == (3, 1)
    assert _read("GRA 3 - 1 LIL 7 Q2 2:09")[:2] == (3, 1)
    assert _read("GRA 3 LIL 1 2nd 5:09") == (3, 1, 2, 309)


def test_stat_between_known_names_gives_no_score():
    with known_team_names("Cercle des Nageurs de Marseille", "Granville WP"):
        p = parse_scoreboard_text("CNM 4 TOL 2 GWP 3 Q2 5:00")
    assert (p["home_score"], p["away_score"]) == (None, None)
    assert p["period"] == 2


def test_without_known_names_reading_is_unchanged():
    # Sans les noms du match, rien ne permet de savoir quel nombre est parasite : lecture historique.
    assert _read("7 GRA 3 LIL 1 2nd", names=None)[:2] == (7, 3)
