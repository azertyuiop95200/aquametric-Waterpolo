"""P2-247 : rapport statistique d'un match importé en plusieurs fichiers vidéo — « ▶ 0:35 » (liste des buts, exclusions)
ne se retrouvait que dans la vidéo assemblée. Le fichier d'origine et l'instant dans ce fichier sont ajoutés ; un seul
fichier ou aucune partie = lien inchangé."""
from analytics.report import _video_play

PARTS = [{"index": 1, "offset": 0.0}, {"index": 2, "offset": 30.0}]


def test_link_names_source_file_and_local_instant():
    html = _video_play("/matches/1#t=", 35.0, PARTS)
    assert 'href="/matches/1#t=35"' in html and "▶ 0:35" in html
    assert "fichier 2 · 0:05" in html
    assert "fichier 1 · 0:05" in _video_play("/matches/1#t=", 5.0, PARTS)


def test_single_file_or_no_link_unchanged():
    assert "fichier" not in _video_play("/m#t=", 35.0, PARTS[:1])
    assert "fichier" not in _video_play("/m#t=", 35.0, None)
    assert _video_play("", 35.0, PARTS) == "–" and _video_play("/m#t=", None, PARTS) == "–"
