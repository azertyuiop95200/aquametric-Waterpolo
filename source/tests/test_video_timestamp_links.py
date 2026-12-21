"""Liens « revoir à t » : un lien YouTube partagé à un instant ne garde jamais son propre instant (P1-120)."""
from urllib.parse import parse_qs, urlparse

from services.video import timestamped_video_url


def _t(url):
    return parse_qs(urlparse(url).query).get("t")


def test_existing_timestamp_is_replaced_not_duplicated():
    link = timestamped_video_url("https://www.youtube.com/watch?v=Guo_UU282pI&t=465s", 30)
    assert _t(link) == ["30s"]
    assert parse_qs(urlparse(link).query)["v"] == ["Guo_UU282pI"]


def test_short_link_start_and_fragment_are_replaced():
    assert timestamped_video_url("https://youtu.be/AAAAAAAAAAA?t=12", 5) == "https://youtu.be/AAAAAAAAAAA?t=5s"
    assert timestamped_video_url("https://youtu.be/AAAAAAAAAAA?si=xY_z&start=90", 7) == \
        "https://youtu.be/AAAAAAAAAAA?si=xY_z&t=7s"
    assert timestamped_video_url("https://www.youtube.com/watch?v=AAAAAAAAAAA#t=1m", 42) == \
        "https://www.youtube.com/watch?v=AAAAAAAAAAA&t=42s"


def test_embed_shorts_and_nocookie_links_become_playable_watch_links():
    for url in ("https://www.youtube.com/embed/AAAAAAAAAAA?start=10",
                "https://www.youtube-nocookie.com/embed/AAAAAAAAAAA",
                "https://www.youtube.com/shorts/AAAAAAAAAAA",
                "https://www.youtube.com/live/AAAAAAAAAAA?si=k"):
        assert timestamped_video_url(url, 61) == "https://www.youtube.com/watch?v=AAAAAAAAAAA&t=61s"


def test_previous_behaviour_kept():
    assert timestamped_video_url("https://youtu.be/AAAAAAAAAAA", 5) == "https://youtu.be/AAAAAAAAAAA?t=5s"
    assert timestamped_video_url("https://www.youtube.com/watch?v=AAAAAAAAAAA&list=PL1", 3).endswith("&t=3s")
    assert timestamped_video_url("https://example.org/video.mp4", 3) == "https://example.org/video.mp4"
    assert timestamped_video_url("pas un lien", 3) == ""


def test_non_finite_instant_opens_the_start():
    assert timestamped_video_url("https://youtu.be/AAAAAAAAAAA", float("inf")) == "https://youtu.be/AAAAAAAAAAA?t=0s"
    assert timestamped_video_url("https://youtu.be/AAAAAAAAAAA", float("nan")) == "https://youtu.be/AAAAAAAAAAA?t=0s"
