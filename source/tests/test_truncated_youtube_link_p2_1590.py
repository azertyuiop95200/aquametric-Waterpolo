"""P2-1590 : un identifiant de vidéo YouTube fait exactement 11 caractères. Avant, 6 suffisaient : un lien tronqué à
l'affichage (« https://youtu.be/dQw4w9W… » copié d'un message) était pris pour une autre vidéo, inexistante (capture et
lecteurs vides, partie enregistrée sous un faux identifiant), sans le dire."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from services.video import normalize_video_url as norm, truncated_youtube_link, youtube_embed, youtube_video_id
from services.youtube_parts import parse_links


def test_video_id_must_have_exactly_eleven_characters():
    for url in ("https://youtu.be/dQw4w9W…", "https://www.youtube.com/watch?v=dQw4w9WgXc",
                "https://www.youtube.com/watch?v=dQw4w9WgXcQQ", "https://youtube.com/shorts/dQw4w9Wg",
                "https://www.youtube.com/live/dQw4w9WgXcQx?si=1", "https://www.youtube.com/embed/dQw4w9"):
        link = norm(url)
        assert youtube_video_id(link) == "" and youtube_embed(link) is None, url
        assert truncated_youtube_link(link), url
    for url in ("https://youtu.be/dQw4w9WgXcQ?t=3", "https://www.youtube.com/watch?app=desktop&v=dQw4w9WgXcQ",
                "https://youtube.com/shorts/dQw4w9WgXcQ?feature=share", "https://www.youtube.com/live/dQw4w9WgXcQ?si=x",
                "https://www.youtube.com/embed/dQw4w9WgXcQ"):
        assert youtube_video_id(norm(url)) == "dQw4w9WgXcQ", url
        assert not truncated_youtube_link(norm(url)), url
    # Pages qui ne désignent pas une vidéo précise : ni vidéo, ni « tronqué ».
    for url in ("https://www.youtube.com/playlist?list=PL1", "https://www.youtube.com/embed/live_stream?channel=UC1",
                "https://www.youtube.com/@club/live", "https://vimeo.com/123456789"):
        assert not truncated_youtube_link(norm(url)), url


def test_truncated_link_in_parts_list_says_truncated():
    parts, errors = parse_links("Q1 https://youtu.be/AAAAAAAAAAA\nQ2 https://youtu.be/BBBBBBB…")
    assert len(errors) == 1 and "tronqué" in errors[0] and "ligne 2" in errors[0], errors


def test_truncated_main_link_is_refused_with_reason():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21590-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Rivales", "video_url": "Match : https://youtu.be/dQw4w9W…",
        "input_device": "desktop"}, follow_redirects=False)
    assert r.status_code == 400 and "tronqué" in r.text, (r.status_code, r.text[:300])
    ok = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Rivales", "video_url": "https://youtu.be/dQw4w9WgXcQ",
        "input_device": "desktop"}, follow_redirects=False)
    assert ok.status_code == 303, ok.text[:300]


def test_query_encoded_once_too_often_is_decoded_p3_1591():
    """P3-1591 : « watch?v%3DID%26t%3D30 » (requête encodée une fois de trop) : la vidéo est reconnue."""
    for url in ("https://www.youtube.com/watch?v%3DdQw4w9WgXcQ", "youtube.com/watch?v%3DdQw4w9WgXcQ%26t%3D30"):
        assert youtube_video_id(norm(url)) == "dQw4w9WgXcQ", url
    assert norm("youtube.com/watch?v%3DdQw4w9WgXcQ%26t%3D30").endswith("watch?v=dQw4w9WgXcQ&t=30")
