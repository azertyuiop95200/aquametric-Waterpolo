"""P3-1601 : ancien lien court « youtube.com/e/ID » reconnu comme la vidéo ID (avant : page générique à capturer)."""
from services.video import truncated_youtube_link, youtube_embed, youtube_video_id


def test_old_short_link_is_the_video():
    for url in ("https://www.youtube.com/e/dQw4w9WgXcQ", "https://youtube.com/e/dQw4w9WgXcQ?t=30",
                "https://m.youtube.com/e/dQw4w9WgXcQ"):
        assert youtube_video_id(url) == "dQw4w9WgXcQ", url


def test_old_short_link_truncated_is_said():
    assert youtube_embed("https://www.youtube.com/e/dQw4w9W") is None
    assert truncated_youtube_link("https://www.youtube.com/e/dQw4w9W")
    assert not truncated_youtube_link("https://www.youtube.com/e/dQw4w9WgXcQ")
