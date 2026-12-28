"""Sonde 597 : lien de liste de lecture / chaîne / recherche YouTube en lien principal — refusé avec la raison.

Avant, accepté comme « page générique à capturer » : partage d'onglet d'une liste de vignettes, ou vidéos enchaînées par
la lecture automatique sans chronologie des parties. Le direct d'une chaîne et le lecteur intégré restent acceptés.
"""
import uuid

from services.video import normalize_video_url as norm, youtube_listing_page, youtube_listing_reason


def test_listing_pages_are_recognised_and_videos_are_not():
    expected = {
        "https://www.youtube.com/playlist?list=PL123": "playlist",
        "youtube.com/@club": "chaîne",
        "https://m.youtube.com/@club/streams": "chaîne",
        "https://www.youtube.com/channel/UC123/videos": "chaîne",
        "https://www.youtube.com/c/ClubPolo": "chaîne",
        "https://www.youtube.com/results?search_query=water+polo": "recherche",
        "https://www.youtube.com/": "accueil",
    }
    for url, kind in expected.items():
        assert youtube_listing_page(norm(url)) == kind, url
        assert "pas une vidéo" in youtube_listing_reason(norm(url)) or "pas à une vidéo" in youtube_listing_reason(norm(url))
    for url in ("https://youtu.be/dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123",
                "https://www.youtube.com/@club/live", "https://www.youtube.com/channel/UC123/live",
                "https://www.youtube.com/embed/videoseries?list=PL123", "https://www.youtube.com/embed/live_stream?channel=UC1",
                "https://www.youtube.com/live/dQw4w9WgXcQ", "https://vimeo.com/123456789",
                "https://example.com/playlist?list=1"):
        assert youtube_listing_page(norm(url)) == "", url
        assert youtube_listing_reason(norm(url)) == "", url


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"s597-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def test_playlist_main_link_is_refused_on_every_creation_route():
    client = _client()
    playlist = "https://www.youtube.com/playlist?list=PL123"
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": "Rivales", "video_url": playlist,
                                                  "input_device": "desktop"}, follow_redirects=False)
    assert r.status_code == 400 and "liste de lecture" in r.text, (r.status_code, r.text[:300])
    r = client.post("/matches", data={"team_name": "Granville", "opponent": "Rivales", "video_url": playlist},
                    follow_redirects=False)
    assert r.status_code == 400 and "liste de lecture" in r.text, (r.status_code, r.text[:300])
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": "Rivales",
                                                  "video_url": "https://www.youtube.com/@club",
                                                  "input_device": "phone"}, follow_redirects=False)
    assert r.status_code == 400 and "chaîne" in r.text, (r.status_code, r.text[:300])
    for ok_url in ("https://www.youtube.com/@club/live", "https://youtu.be/dQw4w9WgXcQ"):
        ok = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": "Rivales",
                                                       "video_url": ok_url, "input_device": "desktop"},
                         follow_redirects=False)
        assert ok.status_code == 303, (ok_url, ok.text[:300])


def test_playlist_in_parts_list_says_playlist():
    from services.youtube_parts import parse_links
    parts, errors = parse_links("Q1 https://youtu.be/AAAAAAAAAAA\nQ2 https://www.youtube.com/playlist?list=PL9")
    assert len(errors) == 1 and "liste de lecture" in errors[0] and "ligne 2" in errors[0], errors
