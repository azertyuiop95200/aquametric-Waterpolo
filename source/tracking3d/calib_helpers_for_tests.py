"""Aide aux tests : petite vidéo synthétique analysée par le pipeline (pas de réseau)."""
import json
from types import SimpleNamespace


def run_small_pipeline(tmp_path, seconds=6):
    from tracking3d.camera import calibrate_from_points
    from tracking3d.config import Config
    from tracking3d.pipeline import run
    from tracking3d.synthetic import generate
    synth = tmp_path / "synth"
    generate(SimpleNamespace(out=str(synth), seconds=seconds, fps=25, width=960, height=540, focal=615,
                             cam=[12.5, -13.0, 9.0], target=[12.5, 9.5, 0.0], seed=3))
    pts = json.loads((synth / "calib_points.json").read_text())
    cam = calibrate_from_points(pts["image_points"], pts["pool_points"], tuple(pts["image_size"]))
    res = run(synth / "video.mp4", cam, tmp_path / "res", Config(), overlay=False, ocr=False, log=lambda *a: None)
    return tmp_path / "res", res
