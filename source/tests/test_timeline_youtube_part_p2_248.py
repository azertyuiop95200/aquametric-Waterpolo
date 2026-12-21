"""P2-248 : match enregistré par plusieurs liens YouTube — les chronologies (page résultat, rapport portable, rapport
statistique) indiquent la partie YouTube et l'instant dans cette vidéo, comme pour les fichiers importés (P2-246/247).
Seules les parties dont le début est calé sont utilisées ; un instant au-delà de la dernière partie connue ne reçoit
aucune partie (rien n'est deviné)."""
from types import SimpleNamespace

import analysis_result_clean_v2 as page
import match_stats_routes
from analytics.report import _video_play

LINKS = [{"url": "https://youtu.be/AAAAAAAAAAA", "video_id": "AAAAAAAAAAA", "duration_s": 600},
         {"url": "https://youtu.be/BBBBBBBBBBB", "video_id": "BBBBBBBBBBB", "duration_s": 300},
         {"url": "https://youtu.be/CCCCCCCCCCC", "video_id": "CCCCCCCCCCC", "duration_s": None}]


def _parts(monkeypatch, links=LINKS):
    monkeypatch.setattr(match_stats_routes, "_youtube_parts", lambda db, match_id: links)
    return page._timeline_parts(object(), SimpleNamespace(id=1, video_path=None, video_source="url"))


def test_youtube_parts_locate_instants(monkeypatch):
    parts = _parts(monkeypatch)
    assert [p["kind"] for p in parts] == ["partie"] * 3 and [p["offset"] for p in parts] == [0, 600, 900]
    info = page._part_info(650, parts)
    assert info["index"] == 2 and abs(info["local_second"] - 50) < 0.01
    assert page._part_info(950, parts)["index"] == 3  # durée de la dernière partie inconnue : début calé suffit


def test_beyond_last_known_part_gets_nothing(monkeypatch):
    parts = _parts(monkeypatch, [dict(LINKS[0]), dict(LINKS[1], duration_s=None), dict(LINKS[2])])
    assert len(parts) == 2  # 3ᵉ partie non calée (durée de la 2ᵉ inconnue)
    two = [dict(LINKS[0]), dict(LINKS[1])]
    parts = _parts(monkeypatch, two)
    assert page._part_info(899, parts)["index"] == 2
    assert page._part_info(1000, parts) is None
    assert _parts(monkeypatch, LINKS[:1]) == []


def test_stats_report_link_names_youtube_part():
    parts = [{"index": 1, "offset": 0.0, "duration": 600, "kind": "partie"},
             {"index": 2, "offset": 600.0, "duration": 300, "kind": "partie"}]
    assert "partie 2 · 0:50" in _video_play("/matches/1/video/at?t=", 650.0, parts)
    assert "partie" not in _video_play("/matches/1/video/at?t=", 1000.0, parts)
