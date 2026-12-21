"""P2-406 : liens YouTube « enveloppés » (redirection Google / Facebook, consentement aux cookies, attribution_link,
YouTube Studio, caractère invisible) reconnus ; enveloppe vers un autre site toujours refusée — test pur."""
from services.video import normalize_video_url as norm, youtube_links, youtube_video_id
from services.youtube_parts import parse_links

VID = "AbCdEf12345"


def test_wrapped_links_give_the_youtube_video():
    cases = [
        f"https://www.google.com/url?sa=t&q=https://www.youtube.com/watch%3Fv%3D{VID}&ved=x",
        f"https://www.google.fr/url?url=https%3A%2F%2Fyoutu.be%2F{VID}%3Fsi%3Dx&sa=U",
        f"https://consent.youtube.com/m?continue=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3D{VID}%26cbrd%3D1&gl=FR",
        f"https://www.youtube.com/attribution_link?a=x&u=/watch%3Fv%3D{VID}%26feature%3Dshare",
        f"https://studio.youtube.com/video/{VID}/edit",
        f"https://l.facebook.com/l.php?u=https%3A%2F%2Fyoutu.be%2F{VID}%3Ffbclid%3Dabc&h=AT0",
        f"Q2 : https://www.youtube.com/watch?v={VID}​",
    ]
    for raw in cases:
        url = norm(raw)
        assert url.startswith("https://") and youtube_video_id(url) == VID, (raw, url)
        parts, errors = parse_links(raw)
        assert not errors and [p["video_id"] for p in parts] == [VID], (raw, errors)
        assert "google." not in parts[0]["url"] and "facebook" not in parts[0]["url"], parts[0]["url"]


def test_wrappers_to_other_sites_stay_refused():
    for raw in ("https://www.google.com/url?q=https://evil.example/watch?v=AbCdEf12345",
                "https://www.youtube.com/redirect?q=https%3A%2F%2Fevil.example%2F",
                "https://l.facebook.com/l.php?u=https%3A%2F%2Fexample.com%2Fv.mp4",
                "https://studio.youtube.com/channel/UC123/videos"):
        assert youtube_video_id(norm(raw)) == "", raw
        assert parse_links(raw)[1], raw


def test_several_wrapped_links_in_one_text_keep_their_order():
    text = ("Q1 https://www.google.com/url?q=https://youtu.be/AAAAAAAAAAA\n"
            "Q2 https://youtu.be/BBBBBBBBBBB\n"
            "Q3 https://consent.youtube.com/m?continue=https%3A%2F%2Fyoutu.be%2FCCCCCCCCCCC")
    assert youtube_links(text) == ["https://youtu.be/AAAAAAAAAAA", "https://youtu.be/BBBBBBBBBBB",
                                   "https://youtu.be/CCCCCCCCCCC"]
    parts, errors = parse_links(text)
    assert not errors and [p["video_id"] for p in parts] == ["AAAAAAAAAAA", "BBBBBBBBBBB", "CCCCCCCCCCC"]
