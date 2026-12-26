"""P1-1341 : un sigle de diffusion à 3 lettres (« GRA », « LIL ») n'était pas reconnu pour un match saisi « Granville –
Lille » (début de nom exigé d'au moins 4 lettres) : les garde-fous des noms connus (P1-576, P2-1280, P1-1340) ne servaient
pas sur ces bandeaux, et le côté de chaque équipe (P2-577) restait « à confirmer »."""
from services.analysis_diagnostics import scoreboard_sides
from services.scoreboard_ocr import broadcast_side_aliases, known_team_names, parse_scoreboard_text


def _read(text, names=("Granville", "Lille")):
    with known_team_names(*names):
        p = parse_scoreboard_text(text)
    return p.get("home_score"), p.get("away_score"), p.get("period"), p.get("clock_seconds")


def test_three_letter_broadcast_codes_used_for_the_pair():
    assert _read("7 GRA 3 LIL 1 2nd")[:3] == (3, 1, 2)
    assert _read("GRA 3 - 1 LIL 28 2:09")[:2] == (3, 1)
    assert _read("4 GRA 3 LIL 1 Q2 5:09") == (3, 1, 2, 309)


def test_prefix_never_shared_or_a_banner_word():
    home, away = broadcast_side_aliases("Granville", "Grasse")
    assert "GRA" not in home and "GRA" not in away
    home, away = broadcast_side_aliases("Lille", "Lille Metropole")
    assert "LIL" not in home and "LIL" not in away
    home, _away = broadcast_side_aliases("Perpignan", "Nice")
    assert "PER" not in home
    home, away = broadcast_side_aliases("Cercle des Nageurs de Marseille", "Pays d'Aix Natation")
    assert "MAR" in home and "PAY" in away and "CER" not in home  # « Cercle » : mot générique


def test_prefix_does_not_unglue_a_name():
    # « NICO » (début de « Nicosie ») ne devient jamais « NIC » + 0.
    with known_team_names("Romeo", "Nicosie"):
        p = parse_scoreboard_text("ROMEO Q17:59 NICO")
    assert (p["home_score"], p["away_score"]) == (None, None)


def _row(second, home, away, text):
    return {"second": second, "home_score": home, "away_score": away, "ocr_confidence": .8, "period": 2,
            "clock_seconds": 300 - second, "numbers": [home, away], "raw_text": text, "is_replay": False,
            "is_break": False, "is_final": False}


def test_sides_proven_by_three_letter_codes():
    rows = [_row(10 * i, 3, 1, f"GRA 3 - 1 LIL Q2 4:{50 - i}") for i in range(1, 5)]
    sides = scoreboard_sides(rows, (["Lille"], ["Granville"]))
    assert sides is not None and sides["left"] == "Granville" and sides["own_side"] == "right"
