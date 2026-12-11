"""P2-287 (passage 181, parcours réel dans Chromium) : la page « Suivi vidéo » d'une vidéo courte demandait l'image à
60 s par défaut -> 404 « Image illisible » et cadre de calibrage vide. L'instant est borné à la dernière image lisible."""
import pytest

pytest.importorskip("cv2")

from tests.test_tracking_routes import _client, _match  # noqa: E402


def test_frame_beyond_video_end_returns_last_image(tmp_path):
    client = _client()
    match_id = _match(client, True, tmp_path)  # vidéo synthétique de 12 s
    for t in ("60", "1e9", "inf"):
        r = client.get(f"/matches/{match_id}/suivi/image?t={t}")
        assert r.status_code == 200, (t, r.text)
        assert r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"


def test_default_instant_fits_short_video(tmp_path):
    client = _client()
    match_id = _match(client, True, tmp_path)
    html = client.get(f"/matches/{match_id}/suivi").text
    assert 'id="t" type="number" min="0" step="1" value="60"' not in html
