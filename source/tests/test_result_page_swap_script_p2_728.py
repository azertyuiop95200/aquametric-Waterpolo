"""P2-728 : `stats-swap-files.js` (cases « A / B inversées », période par fichier, pré-lecture « Temps » / équipe) n'était
chargé sur la page résultat que PENDANT une capture en cours : hors capture, le formulaire « Importer un fichier de stats »
n'offrait aucun de ces réglages par fichier."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
pytest.importorskip("fastapi")


def test_result_page_loads_per_file_settings_script_outside_capture():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "P", "email": f"p2728-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": "Lyon", "opponent": "Nice",
                                                  "video_url": "https://www.youtube.com/watch?v=abc"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="captureReportProgress"' not in html
    assert 'data-swap-target="resultSwapFiles"' in html
    assert html.count('src="/static/stats-swap-files.js"') == 1
    assert html.index('id="statsImportForm"') < html.index('src="/static/stats-swap-files.js"')
