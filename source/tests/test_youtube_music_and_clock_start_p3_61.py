"""P3-61 : liens music.youtube.com déjà enregistrés reconnus ; « t=1:02:03 » et « t=inf » lus correctement."""
from services.video import timestamped_video_url, youtube_embed, youtube_video_id


def test_music_youtube_link_is_recognised_as_youtube():
    url = "https://music.youtube.com/watch?v=dQw4w9WgXcQ&feature=share"
    assert youtube_video_id(url) == "dQw4w9WgXcQ"
    assert youtube_embed(url).startswith("https://www.youtube.com/embed/dQw4w9WgXcQ")
    assert timestamped_video_url(url, 75).endswith("t=75s")


def test_unrelated_host_still_rejected():
    assert youtube_embed("https://music.example.com/watch?v=dQw4w9WgXcQ") is None


def test_clock_and_non_finite_start_tokens():
    from analysis_product_routes import _parse_time_token, _source_start_second

    assert _parse_time_token("1:02:03") == 3723.0
    assert _parse_time_token("12:34") == 754.0
    assert _parse_time_token("1h2m3s") == 3723.0
    assert _parse_time_token("90s") == 90.0
    assert _parse_time_token("inf") == 0.0
    assert _parse_time_token("nan") == 0.0
    assert _source_start_second("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=1:02:03") == 3723.0
