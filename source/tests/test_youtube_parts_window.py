"""Liens « revoir à t » des séquences pour un match en plusieurs liens YouTube (P1-114)."""
from types import SimpleNamespace

import pytest

from services.youtube_parts import part_window

PARTS = [
    {"url": "https://www.youtube.com/watch?v=AAAAAAAAAAA", "video_id": "AAAAAAAAAAA", "duration_s": 600.0},
    {"url": "https://www.youtube.com/watch?v=BBBBBBBBBBB", "video_id": "BBBBBBBBBBB", "duration_s": 600.0},
    {"url": "https://www.youtube.com/watch?v=CCCCCCCCCCC", "video_id": "CCCCCCCCCCC", "duration_s": None},
]


def test_global_instant_opens_the_right_part_at_the_local_instant():
    url, start, end = part_window(PARTS, 700.0, 710.0)
    assert "BBBBBBBBBBB" in url
    assert start == pytest.approx(100.0)
    assert end == pytest.approx(110.0)


def test_window_is_capped_at_the_part_duration():
    url, start, end = part_window(PARTS, 595.0, 610.0)
    assert "AAAAAAAAAAA" in url and start == pytest.approx(595.0) and end == pytest.approx(600.0)


def test_unknown_offset_gives_no_link():
    # partie 2 sans durée relevée : la partie 3 a un décalage inconnu -> aucun lien au-delà de 600 s
    assert part_window(PARTS[:1] + [dict(PARTS[1], duration_s=None)] + PARTS[2:], 1300.0, 1310.0) is None
    # dernière partie sans durée : calée (décalage 1200 s connu)
    assert part_window(PARTS, 1300.0, 1310.0)[1] == pytest.approx(100.0)
    no_duration = [dict(PARTS[0], duration_s=None), PARTS[1]]
    assert part_window(no_duration, 700.0, 710.0) is None


def test_part_without_http_url_falls_back_to_watch_url():
    parts = [dict(PARTS[0], url=""), PARTS[1]]
    url, _, _ = part_window(parts, 10.0, 20.0)
    assert url == "https://www.youtube.com/watch?v=AAAAAAAAAAA"


def test_sequence_links_use_the_right_part():
    pytest.importorskip("sqlalchemy")
    from services.deep_analysis_sequences import _remote_links

    match = SimpleNamespace(video_url=PARTS[0]["url"], video_path="")
    link, embed = _remote_links(match, PARTS, 700.0, 710.0)
    assert "BBBBBBBBBBB" in link and "t=100s" in link
    assert "BBBBBBBBBBB" in embed and "start=100" in embed and "end=110" in embed
    # instant hors des parties calées : aucun lien plutôt qu'un mauvais moment
    assert _remote_links(match, [dict(PARTS[0], duration_s=None), PARTS[1]], 700.0, 710.0) == ("", "")
    # lien unique : comportement inchangé
    single, _ = _remote_links(match, [], 700.0, 710.0)
    assert "AAAAAAAAAAA" in single and "t=700s" in single


def test_moment_url_is_part_aware_and_safe_without_session():
    from services.video_moment import moment_url

    match = SimpleNamespace(id=1, video_url=PARTS[0]["url"], video_path="")
    assert "BBBBBBBBBBB" in moment_url(match, 705.0, PARTS) and "t=105s" in moment_url(match, 705.0, PARTS)
    assert moment_url(match, 705.0, [dict(PARTS[0], duration_s=None), PARTS[1]]) == ""
    # objet sans session SQLAlchemy : parties inconnues -> lien unique comme avant
    assert moment_url(match, 30.0).endswith("t=30s")
