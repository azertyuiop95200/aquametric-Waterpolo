"""P1-2640 (lacune du passage 703, suite de P1-2632) : une COPIE RECOUPÉE d'un fichier (« Q1 fin.mp4 » = la 2ᵉ moitié de
« Q1.mp4 », réencodée) ou deux fichiers qui se chevauchent n'ont pas la même durée : le repère P1-2632 (même durée) ne les
voyait pas, et sans tableau de score lisible la vidéo assemblée doublait ce passage sans un mot. Repère prudent (jamais un
refus, rien n'est retiré) : images presque identiques sur au moins 10 s, correspondance nette ; une autre partie, un plan
figé, ne sont jamais signalés."""
import json
import subprocess
from pathlib import Path

from services.video_parts import _ffmpeg, concat_parts, manifest_path, overlap_sentence
from tests.test_near_duplicate_parts_p1_2632 import _write


def _cut_copy(src: Path, dst: Path, start: float, length: float) -> None:
    subprocess.run([_ffmpeg(), "-loglevel", "error", "-y", "-ss", str(start), "-i", str(src), "-t", str(length),
                    "-c:v", "libx264", "-crf", "30", str(dst)], check=True)


def test_recut_copy_flagged_with_place(tmp_path):
    q1, q2, fin = tmp_path / "Q1.mp4", tmp_path / "Q2.mp4", tmp_path / "Q1 fin.mp4"
    _write(q1, 1, secs=40)
    _write(q2, 2, secs=30)
    _cut_copy(q1, fin, 20, 20)
    manifest = concat_parts([q1, fin, q2], tmp_path / "out.mp4", names=["Q1.mp4", "Q1 fin.mp4", "Q2.mp4"])
    assert "near_duplicates" not in manifest  # durées différentes : pas le repère P1-2632
    overlaps = manifest["overlapping_parts"]
    assert len(overlaps) == 1
    d = overlaps[0]
    assert d["parts"] == [1, 2] and d["names"] == ["Q1.mp4", "Q1 fin.mp4"]
    assert abs(d["start"][0] - 20) <= 0.5 and d["start"][1] <= 0.5
    assert abs(d["seconds"] - 20) <= 0.5
    stored = json.loads(manifest_path(tmp_path / manifest["file"]).read_text(encoding="utf-8"))
    assert stored["overlapping_parts"] == overlaps
    text = overlap_sentence(d)
    assert "parties 1 (« Q1.mp4 ») et 2 (« Q1 fin.mp4 ») : images presque identiques sur 0:20 — de 0:20 de la partie 1" in text
    assert "Rien n’est retiré automatiquement" in text


def test_different_parts_and_still_never_flagged(tmp_path):
    a, b = tmp_path / "A.mp4", tmp_path / "B.mp4"
    _write(a, 5, secs=30)
    _write(b, 6, secs=20)
    assert "overlapping_parts" not in concat_parts([a, b], tmp_path / "out.mp4", names=["A.mp4", "B.mp4"])
    s, c = tmp_path / "S.mp4", tmp_path / "S fin.mp4"
    _write(s, 7, moving=False, secs=30)
    _cut_copy(s, c, 10, 15)
    assert "overlapping_parts" not in concat_parts([s, c], tmp_path / "out2.mp4", names=["S.mp4", "S fin.mp4"])


def test_result_page_and_readme_say_it(monkeypatch):
    from analysis_product_routes import UPLOAD_DIR
    from db import SessionLocal
    from models import Match
    from tests.test_single_video_name_shown_p2_2570 import _match_with_video, _zip_texts
    client, match_id = _match_with_video(monkeypatch, "Q1.mp4")
    with SessionLocal() as db:
        video = UPLOAD_DIR / Path(db.get(Match, match_id).video_path).name
    parts = [{"index": 1, "name": "Q1.mp4", "duration": 40.0, "offset": 0.0},
             {"index": 2, "name": "Q1 fin.mp4", "duration": 20.0, "offset": 40.0}]
    overlap = {"parts": [1, 2], "names": ["Q1.mp4", "Q1 fin.mp4"], "start": [20.0, 0.0], "seconds": 20.0}
    manifest_path(video).write_text(json.dumps({"file": video.name, "parts": parts, "overlapping_parts": [overlap]}),
                                    encoding="utf-8")
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="overlappingParts"' in html
    assert "parties 1 (« Q1.mp4 ») et 2 (« Q1 fin.mp4 ») : images presque identiques sur 0:20" in html
    readme = _zip_texts(client, match_id)[0]
    assert "À VÉRIFIER : parties 1 (« Q1.mp4 ») et 2 (« Q1 fin.mp4 ») : images presque identiques sur 0:20" in readme
    portable = client.get(f"/matches/{match_id}/analysis/report.html").text  # P3-2641 : rapport téléchargé
    assert 'id="overlappingParts"' in portable
    assert "parties 1 (« Q1.mp4 ») et 2 (« Q1 fin.mp4 ») : images presque identiques sur 0:20" in portable
    manifest_path(video).write_text(json.dumps({"file": video.name, "parts": parts}), encoding="utf-8")
    assert 'id="overlappingParts"' not in client.get(f"/matches/{match_id}/analysis/result").text
    assert "images presque identiques sur" not in _zip_texts(client, match_id)[0]


def _pool(path: Path, seed: int, secs: int, fps: int = 25) -> None:
    """Plan large d'une piscine : 14 petites joueuses sur un grand fond (changement au fil du passage < 1 niveau)."""
    import cv2
    import numpy as np
    rng, w, h = np.random.default_rng(seed), 960, 540
    bg = np.zeros((h, w, 3), np.uint8)
    bg[:] = (170, 120, 40)
    for x in range(0, w, 80):
        cv2.line(bg, (x, 0), (x, h), (200, 160, 80), 2)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    pts, vel = rng.uniform([100, 100], [860, 500], (14, 2)), rng.uniform(-1.5, 1.5, (14, 2))
    for _ in range(secs * fps):
        vel = np.clip(vel + rng.normal(0, 0.2, (14, 2)), -2, 2)
        pts = np.clip(pts + vel, [80, 80], [880, 520])
        frame = bg.copy()
        for i, (x, y) in enumerate(pts):
            cv2.circle(frame, (int(x), int(y)), 9, (255, 255, 255) if i < 7 else (30, 30, 200), -1)
        writer.write(frame)
    writer.release()


def test_wide_pool_shot_copy_flagged_other_quarter_not(tmp_path):
    """Plan large réaliste : le seuil absolu « plan figé » de P1-2632 (changement < 1) l'aurait écarté ; la copie réduite
    et recompressée d'une fin de partie est signalée, une autre partie filmée du même endroit ne l'est pas."""
    q1, q2, fin = tmp_path / "Q1.mp4", tmp_path / "Q2.mp4", tmp_path / "fin.mp4"
    _pool(q1, 1, 40)
    _pool(q2, 2, 30)
    assert "overlapping_parts" not in concat_parts([q1, q2], tmp_path / "o.mp4", names=["Q1.mp4", "Q2.mp4"])
    subprocess.run([_ffmpeg(), "-loglevel", "error", "-y", "-ss", "22", "-i", str(q1), "-vf", "scale=640:360",
                    "-c:v", "libx264", "-crf", "34", str(fin)], check=True)
    overlaps = concat_parts([q1, q2, fin], tmp_path / "o2.mp4", names=["Q1.mp4", "Q2.mp4", "fin.mp4"])["overlapping_parts"]
    assert [d["parts"] for d in overlaps] == [[1, 3]]
    assert abs(overlaps[0]["start"][0] - 22) <= 0.5 and abs(overlaps[0]["seconds"] - 18) <= 0.5


def test_portable_report_says_near_duplicate_p3_2641(monkeypatch):
    """P3-2641 : le rapport téléchargé (« Télécharger le rapport (HTML) ») taisait la copie réencodée (P1-2632)."""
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
    portable = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert 'id="nearDuplicateParts"' in portable
    assert "parties 1 (« Q1.mp4 ») et 2 (« Q1 copie.mp4 ») de même durée" in portable
    manifest_path(video).write_text(json.dumps({"file": video.name, "parts": parts}), encoding="utf-8")
    assert 'id="nearDuplicateParts"' not in client.get(f"/matches/{match_id}/analysis/report.html").text


def test_pair_already_measured_by_board_not_repeated():
    """Recouvrement déjà mesuré par le chrono du tableau (diagnostic P2-1470, plus précis) : pas d'avis en double."""
    from services.video_parts import overlap_sentences
    manifest = {"overlapping_parts": [
        {"parts": [1, 2], "names": ["P1.mp4", "P2.mp4"], "start": [70.0, 0.0], "seconds": 20.0},
        {"parts": [1, 3], "names": ["P1.mp4", "P3.mp4"], "start": [10.0, 0.0], "seconds": 30.0}]}
    told = overlap_sentences(manifest, [{"parts": [1, 2], "names": ["P1.mp4", "P2.mp4"]}])
    assert len(told) == 1 and "parties 1 (« P1.mp4 ») et 3 (« P3.mp4 »)" in told[0]
    assert len(overlap_sentences(manifest, None)) == 2
    assert overlap_sentences(None) == [] and overlap_sentences({"overlapping_parts": [{"parts": [1]}]}) == []
