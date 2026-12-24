"""P1-1382 : sigle de DROITE lu avec un chiffre à la place de sa dernière lettre, collé entre le score et le chrono
(« GRA2:1LI1205:00 » pour « GRA 2 : 1 LIL 2Q 5:00 », bandeau clair 11 px CRF 44) : ni score ni chrono. Avec les noms du
match, le sigle est rendu seulement si une paire de score le précède immédiatement et qu'un chrono le suit."""
import services.scoreboard_ocr as so

TEAMS = (["GRANVILLE", "Granville"], ["LILLE", "Lille"])


def _parse(text, names=True):
    if not names:
        return so.parse_scoreboard_text(text)
    with so.known_team_names(*TEAMS):
        return so.parse_scoreboard_text(text)


def test_right_name_glued_between_score_and_clock_is_repaired():
    for text in ("GRA2:1LI1205:00", "GR42:1LI1205:00"):
        p = _parse(text)
        assert (p["home_score"], p["away_score"], p["clock_seconds"]) == (2, 1, 300), text
    p = _parse("GRA 2:1 LI1 5:00")
    assert (p["home_score"], p["away_score"]) == (2, 1)


def test_nothing_changed_without_names_score_pair_or_clock():
    assert _parse("GRA2:1LI1205:00", names=False)["home_score"] is None      # sans les noms : rien deviné
    assert _parse("GRA21LI1205:00")["home_score"] is None                     # pas de paire à tiret / deux-points
    assert _parse("GRA2:1LI1")["normalized_text"] == "GRA2:1LI1"              # pas de chrono derrière
    assert "LI8" in _parse("GRA2:1LI8205:00")["normalized_text"]            # 8 ne ressemble pas à L : non rendu
