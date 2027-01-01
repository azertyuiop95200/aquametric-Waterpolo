"""P1-2632 (sonde 703 `sonde_deux_fichiers.py --sans-xml --doublon video-reenc --q1-sans-bandeau …`) : la même partie importée
deux fois mais RÉENCODÉE (« Q1.mp4 » et « Q1 copie.mp4 ») échappait à l'empreinte exacte (P1-295) ; sans tableau de score
lisible (P1-1534), la vidéo assemblée doublait ce passage sans un mot. Repère prudent (jamais un refus) : même durée et
images presque identiques aux mêmes instants de chaque partie ; une autre partie de même durée, ou un plan figé, n'est
jamais signalée."""
import json
import subprocess
import uuid
from pathlib import Path

import cv2
import numpy as np

from services.video_parts import _ffmpeg, concat_parts, manifest_path


def _write(path: Path, seed: int, moving: bool = True, secs: int = 12, fps: int = 25) -> None:
    rng = np.random.default_rng(seed)
    w, h = 640, 360
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    pts, vel = rng.uniform([0, 0], [w, h], (8, 2)), rng.uniform(-6, 6, (8, 2))
    for _ in range(secs * fps):
        frame = np.full((h, w, 3), (190, 135, 35), np.uint8)
        if moving:
            pts = (pts + vel) % [w, h]
        for x, y in pts:
            cv2.circle(frame, (int(x), int(y)), 22, (250, 250, 250), -1)
        writer.write(frame)
    writer.release()


def _reencoded_copy(src: Path, dst: Path) -> None:
    subprocess.run([_ffmpeg(), "-loglevel", "error", "-y", "-i", str(src), "-c:v", "libx264", "-crf", "30", str(dst)],
                   check=True)


def test_reencoded_copy_flagged_other_part_not(tmp_path):
    q1, q2, copy = tmp_path / "Q1.mp4", tmp_path / "Q2.mp4", tmp_path / "Q1 copie.mp4"
    _write(q1, 1)
    _write(q2, 2)  # même durée, autre contenu
    _reencoded_copy(q1, copy)
    manifest = concat_parts([q1, copy, q2], tmp_path / "out.mp4", names=["Q1.mp4", "Q1 copie.mp4", "Q2.mp4"])
    assert manifest["near_duplicates"] == [{"parts": [1, 2], "names": ["Q1.mp4", "Q1 copie.mp4"]}]
    stored = json.loads(manifest_path(tmp_path / manifest["file"]).read_text(encoding="utf-8"))
    assert stored["near_duplicates"] == manifest["near_duplicates"]
    clean = concat_parts([q1, q2], tmp_path / "out2.mp4", names=["Q1.mp4", "Q2.mp4"])
    assert "near_duplicates" not in clean


def test_still_parts_never_flagged(tmp_path):
    a, b = tmp_path / "A.mp4", tmp_path / "B.mp4"
    _write(a, 3, moving=False)
    _reencoded_copy(a, b)
    manifest = concat_parts([a, b], tmp_path / "out.mp4", names=["A.mp4", "B.mp4"])
    assert "near_duplicates" not in manifest  # plan figé : ressemblance non probante


def test_result_page_says_it(monkeypatch):
    from analysis_product_routes import UPLOAD_DIR
    from db import SessionLocal
    from models import Match
    from tests.test_single_video_name_shown_p2_2570 import _match_with_video
    client, match_id = _match_with_video(monkeypatch, "Q1.mp4")
    with SessionLocal() as db:
        video = UPLOAD_DIR / Path(db.get(Match, match_id).video_path).name
    parts = [{"index": 1, "name": "Q1.mp4", "duration": 12.0, "offset": 0.0},
             {"index": 2, "name": "Q1 copie.mp4", "duration": 12.0, "offset": 12.0}]
    manifest_path(video).write_text(json.dumps({"file": video.name, "parts": parts, "near_duplicates": [
        {"parts": [1, 2], "names": ["Q1.mp4", "Q1 copie.mp4"]}]}), encoding="utf-8")
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="nearDuplicateParts"' in html
    assert "parties 1 (« Q1.mp4 ») et 2 (« Q1 copie.mp4 ») de même durée" in html
    assert "Rien n’est retiré automatiquement" in html
    from tests.test_single_video_name_shown_p2_2570 import _zip_texts
    readme = _zip_texts(client, match_id)[0]
    assert "À VÉRIFIER : parties 1 (« Q1.mp4 ») et 2 (« Q1 copie.mp4 ») de même durée" in readme
    manifest_path(video).write_text(json.dumps({"file": video.name, "parts": parts}), encoding="utf-8")
    assert 'id="nearDuplicateParts"' not in client.get(f"/matches/{match_id}/analysis/result").text
    assert "À VÉRIFIER : parties" not in _zip_texts(client, match_id)[0]
