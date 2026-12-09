"""P2-205 : une vidéo .ogv acceptée à l'import du site l'est aussi au suivi 3D et au logiciel local."""
import ast
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _set_literal(path: Path, name: str) -> set:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            value = node.value.left if isinstance(node.value, ast.BinOp) else node.value
            return set(ast.literal_eval(value))
    raise AssertionError(name)


def test_formats_directs_du_site_tous_acceptes_par_le_suivi_3d():
    site = _set_literal(ROOT / "premium_ingest_routes.py", "ALLOWED_VIDEO_EXTENSIONS")
    suivi = _set_literal(ROOT / "tracking3d_routes.py", "VIDEO_EXT")
    assert {".ogv", ".ogg"} <= suivi
    assert site - suivi == set(), site - suivi


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg absent")
def test_opencv_lit_une_video_theora_avec_son_nombre_d_images(tmp_path):
    cv2 = pytest.importorskip("cv2")
    path = tmp_path / "q1.ogv"
    out = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10",
                          "-t", "2", "-c:v", "libtheora", str(path)], capture_output=True)
    if out.returncode != 0:
        pytest.skip("encodeur theora absent")
    cap = cv2.VideoCapture(str(path))
    assert cap.isOpened()
    assert abs(cap.get(cv2.CAP_PROP_FPS) - 10.0) < 0.01
    frames = 0
    while cap.read()[0]:
        frames += 1
    assert frames == 20
