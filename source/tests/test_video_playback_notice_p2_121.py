"""P2-121 : une vidéo illisible dans le navigateur (HEVC d'iPhone, fichier absent) affiche un message français."""
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_JS = ROOT / "static" / "app.js"


def test_app_js_has_french_playback_notice_p2_121():
    js = APP_JS.read_text(encoding="utf-8")
    assert "videoPlaybackNotice" in js
    assert "HEVC/H.265" in js and "ne sont pas affectées" in js
    assert "addEventListener('error'" in js and ",true);" in js  # capture : l'erreur média ne remonte pas


def test_base_template_busts_app_js_cache_p2_121():
    base = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    import re
    m = re.search(r"app\.js\?v=12\.2\.0&r=(\d{8})", base)
    assert m and int(m.group(1)) >= 20261206  # P2-338 : relevé à chaque modification d'app.js


def test_playback_notice_behaviour_with_node_p2_121():
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("node indisponible")
    out = subprocess.run([node, str(ROOT / "tests" / "js" / "video_playback_notice_check.js"), str(APP_JS)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    assert lines == ["initial 1 true", "no dup 1", "network err ignored 1", "decode 2",
                     "source 3 Cette vidéo ne peut pas être l"]
