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


def test_pasted_links_without_scheme_or_with_text_are_normalized():
    """P2-56 : lien sans https://, music.youtube.com, lien entouré de texte."""
    from services.video import normalize_video_url as norm, youtube_video_id
    cases = {"youtube.com/watch?v=AbCdEf12345": "https://youtube.com/watch?v=AbCdEf12345",
             "www.youtube.com/watch?v=AbCdEf12345": "https://www.youtube.com/watch?v=AbCdEf12345",
             "https://music.youtube.com/watch?v=AbCdEf12345": "https://www.youtube.com/watch?v=AbCdEf12345",
             "Match Q1 : https://youtu.be/AbCdEf12345?si=z.": "https://youtu.be/AbCdEf12345?si=z"}
    for raw, want in cases.items():
        assert norm(raw) == want and youtube_video_id(norm(raw)) == "AbCdEf12345", raw
    for url in ("https://evil.example/youtube.com/live/AbCdEf12345", "notyoutube.com/watch?v=AbCdEf12345",
                "https://example.com/v.mp4"):
        assert youtube_video_id(norm(url)) == "", url


def test_parse_links_extracts_links_from_numbered_lines():
    from services.youtube_parts import parse_links
    parts, errors = parse_links("Q1 : youtu.be/AAAAAAAAAAA\n2. https://www.youtube.com/watch?v=BBBBBBBBBBB\n")
    assert not errors and [p["video_id"] for p in parts] == ["AAAAAAAAAAA", "BBBBBBBBBBB"]
    assert parts[0]["url"] == "https://youtu.be/AAAAAAAAAAA"
    assert parse_links("https://example.com/x")[1]
