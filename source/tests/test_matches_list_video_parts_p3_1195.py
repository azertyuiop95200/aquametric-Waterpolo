"""P3-1195 : « Vos matchs » — colonne Vidéo d'un match en plusieurs liens YouTube (ou fichiers importés) : « YouTube »
seul, sans dire que la vidéo est en plusieurs parties. Maintenant « YouTube (3 liens) » ; un seul lien : inchangé."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_youtube_parts_count_in_matches_list():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p31195-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    for extra in ("https://youtu.be/9bZkp7q19f0\nhttps://youtu.be/kJQP7kiw5Fk", ""):
        r = client.post("/analysis/url/create", data={"team_name": "Lyon", "opponent": "Multi" if extra else "Single",
                                                     "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                                     "extra_video_urls": extra}, follow_redirects=False)
        assert r.status_code == 303
    page = client.get("/matches").text
    rows = re.findall(r"<tr>.*?</tr>", page, flags=re.S)
    multi = next(r for r in rows if "Multi" in r)
    single = next(r for r in rows if "Single" in r)
    assert "YouTube <small class=\"video-parts-count\">(3 liens)</small>" in multi
    assert "video-parts-count" not in single
