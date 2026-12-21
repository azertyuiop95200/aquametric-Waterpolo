"""P1-296 : la page de capture réellement servie (chaîne v4→v16) contient la garde « lecteur figé »
et son script reste du JavaScript valide."""
import os
import re
import shutil
import subprocess
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app


def _page():
    client = TestClient(app)
    email = f"stall-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/register", data={"name": "Stall", "email": email, "password": "password123"},
                    follow_redirects=False)
    assert r.status_code == 303
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Adversaire P1-296",
        "video_url": "https://www.youtube.com/watch?v=Guo_UU282pI",
    }, follow_redirects=False)
    assert r.status_code == 303
    match_id = int(r.headers["location"].split("/matches/", 1)[1].split("/", 1)[0])
    page = client.get(f"/matches/{match_id}/analysis/browser-capture")
    assert page.status_code == 200
    return page.text


def test_page_servie_contient_la_garde_lecteur_fige():
    html = _page()
    assert "function embeddedPlayersStalled()" in html
    assert "function enterStallPause(" in html
    assert "function checkStallResume()" in html
    guard = html.split("function adaptiveQualityGuard(){", 1)[1].split("}", 1)[0]
    assert "embeddedQualityPoor()" in guard
    assert "adaptiveQualityGuard();" in html.split("function tickUi(){", 1)[1][:200]
    assert "qualityPaused=false;stallPaused=false;" in html


def test_scripts_de_la_page_restent_du_javascript_valide():
    node = shutil.which("node")
    if node is None:
        return
    html = _page()
    scripts = [s for s in re.findall(r"<script(?![^>]*\b(?:src|type)=)[^>]*>(.*?)</script>", html, re.S) if s.strip()]
    assert scripts
    for body in scripts:
        out = subprocess.run([node, "-e", "const AF=(async function(){}).constructor;new AF(require('fs').readFileSync(0,'utf8'))"],
                             input=body, capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, out.stderr[:800]
