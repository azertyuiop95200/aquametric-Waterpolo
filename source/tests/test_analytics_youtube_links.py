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


def test_links_pasted_without_scheme_are_completed_for_youtube_only():
    from services.video import normalize_video_url
    from services.youtube_parts import parse_links
    assert normalize_video_url(' youtu.be/dQw4w9WgXcQ ') == 'https://youtu.be/dQw4w9WgXcQ'
    assert normalize_video_url('www.youtube.com/watch?v=dQw4w9WgXcQ') == 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'
    assert normalize_video_url('evil.com/youtube.com/watch?v=x') == 'evil.com/youtube.com/watch?v=x'
    assert normalize_video_url('https://youtu.be/abc') == 'https://youtu.be/abc'
    parts, errors = parse_links('youtu.be/dQw4w9WgXcQ\nm.youtube.com/watch?v=abcdefghijk')
    assert not errors and [p['video_id'] for p in parts] == ['dQw4w9WgXcQ', 'abcdefghijk']
    assert parts[0]['url'].startswith('https://')
