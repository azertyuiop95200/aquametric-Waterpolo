"""Formats de liens YouTube reconnus (directs, live, nocookie) — test pur."""
from services.video import youtube_embed


def test_live_and_nocookie_links_are_youtube():
    for url in ("https://www.youtube.com/live/AbCdEf12345?si=x", "https://m.youtube.com/watch?v=AbCdEf12345",
                "https://www.youtube-nocookie.com/embed/AbCdEf12345", "https://youtu.be/AbCdEf12345?t=30",
                "https://www.youtube.com/watch?feature=share&v=AbCdEf12345"):
        assert youtube_embed(url) == "https://www.youtube.com/embed/AbCdEf12345?enablejsapi=1&playsinline=1", url


def test_lookalike_hosts_are_rejected():
    for url in ("https://evil.example/youtube.com/live/AbCdEf12345", "https://youtube.com.evil.example/live/AbCdEf12345",
                "javascript:alert(1)//youtube.com/live/AbCdEf12345", ""):
        assert youtube_embed(url) is None, url
