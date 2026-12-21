"""P1-563 : chiffre des minutes perdu par l'OCR (« Q2 :31 » pour « Q2 0:31 ») : le numéro de période devenait les minutes
du chrono (2:31 au lieu de 0:31 → instant faux dans la frise des périodes). Désormais : chrono inconnu (on ne devine pas
« 0 » : « 5 » a pu être perdu aussi), période et score toujours lus."""
import pytest

from services.scoreboard_ocr import parse_scoreboard_text


@pytest.mark.parametrize("text,period", [
    ("Q2 :31 CNM 3 2 GWP", 2), ("P3 :05 CNM 3 2 GWP", 3), ("PER 4 :12 CNM 3 2 GWP", 4), ("Q2 :31.4 CNM 3 2 GWP", 2),
    ("q1 :45 cnm 3 2 gwp", 1),
])
def test_period_number_is_never_clock_minutes(text, period):
    r = parse_scoreboard_text(text)
    assert r["clock_seconds"] is None
    assert r["period"] == period
    assert (r["home_score"], r["away_score"]) == (3, 2)


@pytest.mark.parametrize("text,clock", [
    ("Q2 0:31 CNM 3 2 GWP", 31), ("Q2 5:31 CNM 3 2 GWP", 331), ("Q2 5 :31 CNM 3 2 GWP", 331),
    ("QT 3:22 CNM 1 0 GWP", 202), ("CNM 3 2 GWP 5 :31 Q2", 331), ("Q2 05:31 CNM 3 2 GWP", 331),
])
def test_real_clocks_unchanged(text, clock):
    assert parse_scoreboard_text(text)["clock_seconds"] == clock
