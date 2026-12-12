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


def test_legacy_v_and_watch_path_links_are_recognized():
    """P2-85 : /v/ID (ancien lecteur) et /watch/ID (liens d'applications) — même vidéo, lien horodaté standard."""
    from services.video import normalize_video_url as norm, timestamped_video_url, youtube_video_id
    from services.benchmark_matches import youtube_video_id as bench_id
    for raw in ("https://www.youtube.com/v/AbCdEf12345?version=3", "youtube.com/watch/AbCdEf12345",
                "https://m.youtube.com/watch/AbCdEf12345?si=x"):
        url = norm(raw)
        assert youtube_video_id(url) == "AbCdEf12345", raw
        assert bench_id(url) == "AbCdEf12345", raw
        assert timestamped_video_url(url, 75) == "https://www.youtube.com/watch?v=AbCdEf12345&t=75s", raw
    # Le format classique garde son propre lien (paramètres conservés) et le benchmark le lit toujours.
    assert timestamped_video_url("https://www.youtube.com/watch?v=AbCdEf12345&list=X", 5).endswith("&list=X&t=5s")
    assert bench_id("https://www.youtube.com/watch?v=AbCdEf12345") == "AbCdEf12345"
    assert youtube_video_id("https://evil.example/youtube.com/v/AbCdEf12345") == ""


def test_tracking3d_accepts_watch_path_links():
    """P2-85 : le module Tracking 3D lit aussi /watch/ID."""
    from tracking3d.youtube import normalize_youtube_url
    assert normalize_youtube_url("youtube.com/watch/AbCdEf12345") == "https://www.youtube.com/watch?v=AbCdEf12345"


def test_uppercase_scheme_and_host_are_recognized():
    """P2-332 : « Youtube.com/… » (majuscule du clavier d'un téléphone), « HTTPS://WWW.YOUTUBE.COM/… » : même vidéo ;
    l'identifiant (sensible à la casse) n'est jamais modifié."""
    from services.video import normalize_video_url as norm, youtube_video_id, youtube_links
    cases = {"Youtube.com/watch?v=AbCdEf12345": "https://youtube.com/watch?v=AbCdEf12345",
             "Youtu.be/AbCdEf12345": "https://youtu.be/AbCdEf12345",
             "HTTPS://WWW.YOUTUBE.COM/watch?v=AbCdEf12345": "https://www.youtube.com/watch?v=AbCdEf12345",
             "https://music.YouTube.com/watch?v=AbCdEf12345": "https://www.youtube.com/watch?v=AbCdEf12345"}
    for raw, want in cases.items():
        assert norm(raw) == want and youtube_video_id(norm(raw)) == "AbCdEf12345", raw
    assert youtube_embed("https://www.YouTube.com/embed/AbCdEf12345") == \
        "https://www.youtube.com/embed/AbCdEf12345?enablejsapi=1&playsinline=1"
    assert youtube_links("Q1 Youtu.be/AAAAAAAAAAA Q2 WWW.YOUTUBE.COM/watch?v=BBBBBBBBBBB") == \
        ["https://youtu.be/AAAAAAAAAAA", "https://www.youtube.com/watch?v=BBBBBBBBBBB"]
    for url in ("https://YOUTUBE.COM.evil.example/watch?v=AbCdEf12345", "https://Evil.example/youtube.com/v/AbCdEf12345"):
        assert youtube_video_id(norm(url)) == "", url


def test_benchmark_video_id_ignores_badly_encoded_suffix():
    """P2-332 : « v=ID%26t=3 » ne doit pas donner « ID&t=3 » (le match de référence serait manqué)."""
    from services.benchmark_matches import youtube_video_id as bench_id
    assert bench_id("https://www.youtube.com/watch?v=AbCdEf12345%26t=3") == "AbCdEf12345"
    assert bench_id("https://youtu.be/AbCdEf12345") == "AbCdEf12345"
    assert bench_id("https://www.youtube.com/watch?v=short") is None


def test_timestamped_link_keeps_only_recognized_video_id():
    """P2-332 : « v=ID%26t=3 » → lien « revoir à t » avec v=ID (pas « ID&t=3 », vidéo introuvable)."""
    from services.video import timestamped_video_url
    assert timestamped_video_url("https://www.youtube.com/watch?v=AbCdEf12345%26t=3", 42) == \
        "https://www.youtube.com/watch?v=AbCdEf12345&t=42s"
    assert timestamped_video_url("https://www.youtube.com/watch?v=AbCdEf12345&list=PLx&t=5s", 7) == \
        "https://www.youtube.com/watch?v=AbCdEf12345&list=PLx&t=7s"
