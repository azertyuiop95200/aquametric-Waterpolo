"""P2-336 : chapitres GoPro (découpage automatique ~4 Go) assemblés dans l'ordre du match."""
from services.natural_order import natural_key


def test_new_gopro_chapters_follow_recording_then_chapter():
    names = ["GX010043.MP4", "GX020042.MP4", "GX010042.MP4", "GX030042.MP4", "GX020043.MP4"]
    assert sorted(names, key=natural_key) == [
        "GX010042.MP4", "GX020042.MP4", "GX030042.MP4", "GX010043.MP4", "GX020043.MP4"]
    # H.264 (GH) et minuscules
    assert sorted(["gh020007.mp4", "gh010008.mp4", "gh010007.mp4"], key=natural_key) == [
        "gh010007.mp4", "gh020007.mp4", "gh010008.mp4"]


def test_old_gopro_scheme_gopr_is_first_chapter():
    names = ["GP010012.MP4", "GOPR0013.MP4", "GP020012.MP4", "GOPR0012.MP4", "GP010013.MP4"]
    assert sorted(names, key=natural_key) == [
        "GOPR0012.MP4", "GP010012.MP4", "GP020012.MP4", "GOPR0013.MP4", "GP010013.MP4"]


def test_non_gopro_names_unchanged_and_keys_comparable():
    # un nom qui ressemble sans correspondre exactement garde l'ordre naturel habituel
    assert natural_key("GX010042 copie.MP4") == [["gx", 10042, " copie"], ".mp4"]  # P1-400 : [nom, extension]
    assert sorted(["Q10.mp4", "Q2.mp4"], key=natural_key) == ["Q2.mp4", "Q10.mp4"]
    # mélange GoPro / autres noms : pas d'erreur de comparaison
    mixed = ["Q2.mp4", "GX010042.MP4", "1 periode.mp4", "GOPR0001.MP4"]
    assert len(sorted(mixed, key=natural_key)) == 4
