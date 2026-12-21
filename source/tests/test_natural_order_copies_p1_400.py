"""P1-400 : le nom sans extension est comparé avant l'extension — « match.mp4 » avant « match (1).mp4 »."""
import pytest

from services.natural_order import natural_key


@pytest.mark.parametrize("names", [
    ["match.mp4", "match (1).mp4", "match (2).mp4", "match (10).mp4"],   # copies numérotées (navigateur, téléphone)
    ["Q1.mp4", "Q1-suite.mp4", "Q1_b.mp4", "Q2.mp4"],                      # suite d'une partie
    ["video.MOV", "video-2.MOV", "video-3.MOV"],
    ["Match.mp4", "Match 2.mp4", "Match 3.mp4"],
])
def test_unsuffixed_name_comes_first(names):
    assert sorted(reversed(names), key=natural_key) == names


def test_keys_stay_comparable_and_extension_breaks_ties():
    mixed = ["", "1a", "a", "10", "GX020042.MP4", "GOPR0042.MP4", "Q2.mp4", "Première période.mp4", ".mp4", "x"]
    assert len(sorted(mixed, key=natural_key)) == len(mixed)
    # même nom, extensions différentes : ordre stable par extension, nom d'abord
    assert sorted(["q1.mp4", "q1.mov", "q0.mp4"], key=natural_key) == ["q0.mp4", "q1.mov", "q1.mp4"]
    # GoPro inchangé : chapitres d'un enregistrement à la suite
    assert sorted(["GX010043.MP4", "GX020042.MP4", "GX010042.MP4"], key=natural_key) == [
        "GX010042.MP4", "GX020042.MP4", "GX010043.MP4"]
