"""P3-2120 (sonde 652) : « (5:30 de jeu période réglée à 7:00) » — virgule devant une durée réglée, pas devant « si les périodes durent »."""
from services.analysis_diagnostics import capture_start_sentence


def test_set_length_has_comma():
    start = {"period": 1, "clock": 90, "second": 30.0, "missing_play_s": 330, "period_length_s": 420}
    s = capture_start_sentence(start, {"second": 30})
    assert "(5:30 de jeu, période réglée à 7:00)" in s
    assert "au moins 5:00 de ce début de Q1 ne sont pas dans le lien" in s


def test_assumed_length_no_comma():
    start = {"period": 1, "clock": 90, "second": 30.0, "missing_play_s": 390, "period_length_s": 480, "assumed": True}
    s = capture_start_sentence(start, {"second": 30})
    assert "(6:30 de jeu si les périodes durent 8:00 (durée de période non réglée" in s
