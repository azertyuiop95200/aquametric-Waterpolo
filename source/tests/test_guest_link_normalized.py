"""Mode invité : lien YouTube collé sans https:// accepté comme à l'import (P2-56 / P2-75)."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app


def test_guest_accepts_youtube_link_without_scheme():
    client = TestClient(app)
    r = client.post("/guest", data={"video_url": "Match : youtu.be/AAAAAAAAAAA"})
    assert r.status_code == 200
    assert "https://www.youtube.com/embed/AAAAAAAAAAA" in r.text
    assert client.post("/guest", data={"video_url": "ftp://exemple/x"}).status_code == 400
    assert 'type="url" name="video_url"' not in client.get("/guest").text
