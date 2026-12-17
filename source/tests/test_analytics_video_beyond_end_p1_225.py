"""P1-225 : instant vidéo au-delà de la fin de la vidéo du match retiré à l'import (événement gardé, signalé)."""
from analytics.app_bridge import merge_csv_files

CSV = (
    "periode,chrono,equipe,joueur,type,issue,video_s\n"
    "1,7:30,A,5,tir,but,95\n"
    "1,6:10,B,3,tir,arret,1000000000\n"
)


def test_video_beyond_duration_is_cleared_and_reported():
    conflicts = []
    text, parsed, errors, _ = merge_csv_files([("m.csv", CSV)], conflicts=conflicts, video_duration_s=3600)
    assert len(parsed) == 2  # l'événement reste compté
    lines = text.strip().splitlines()
    assert ",95," in lines[1] or lines[1].split(",")[10] == "95"
    assert "1000000000" not in text
    notes = [c for c in conflicts if c.startswith("instant vidéo")]
    assert len(notes) == 1 and "1:00:00" in notes[0] and "à vérifier" in notes[0]


# P1-587 : durée inconnue = instants plausibles (< 24 h) gardés tels quels ; 1e9 s (31 ans) est désormais retiré
# par le plafond absolu (tests/test_video_s_too_large_p1_587.py).
CSV_LONG = CSV.replace("1000000000", "50000")


def test_unknown_duration_keeps_instants():
    conflicts = []
    text, parsed, _, _ = merge_csv_files([("m.csv", CSV_LONG)], conflicts=conflicts)
    assert "50000" in text
    assert not [c for c in conflicts if c.startswith("instant vidéo")]


def test_instant_within_tolerance_kept():
    csv_text = "periode,chrono,equipe,joueur,type,issue,video_s\n1,7:30,A,5,tir,but,3601\n"
    text, parsed, _, _ = merge_csv_files([("m.csv", csv_text)], conflicts=[], video_duration_s=3600)
    assert "3601" in text


def test_invalid_duration_ignored():
    for bad in (0, -5, float("nan"), float("inf"), "x"):
        text, _, _, _ = merge_csv_files([("m.csv", CSV_LONG)], conflicts=[], video_duration_s=bad)
        assert "50000" in text
