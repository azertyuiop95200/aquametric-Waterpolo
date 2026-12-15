"""Banc d'essai de la calibration sur les VRAIES images d'un match (plan d'amélioration, étape A).

Mesures sans aucune annotation manuelle, calculées sur des images réparties dans un extrait :
  * bord_px   : écart médian entre le contour du bassin projeté et le bord de l'eau vu (image de 640 px) ;
  * plots_px  : écart médian entre les plots colorés vus sur la plage et le repère réglementaire le plus proche ;
  * iou       : recouvrement plan d'eau projeté / plan d'eau vu ;
  * bonne     : image où bord_px ≤ 6 et (plots_px ≤ 8 ou aucun plot vu).
Objectif de l'étape A : au moins 95 % d'images « bonnes ». Le contrôle visuel final reste l'image de
diagnostic (lignes du bassin tracées sur l'image).
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import numpy as np

from .calib_check import WORK_W, edge_error, iou
from .world_fit import _COLOR_X, DECK_Y, find_markers, sample_frames

GOOD_EDGE = 6.0
GOOD_MARK = 8.0
_RUNNING: dict[str, threading.Thread] = {}


def marker_error(cam, fr, sc, L=25.0, W=20.0, m=(1.0, 1.0, 0.3, 0.3)):
    obs = getattr(fr, "markers", None)
    if obs is None or not len(obs):
        return None
    errs = []
    for x, y, c in obs:
        base = _COLOR_X.get(int(c))
        xs = sorted(set(list(base) + [L - v for v in base] + ([L / 2] if int(c) == 3 else [])))
        pts = np.array([[v, W + m[3] + DECK_Y, 0.15] for v in xs] + [[v, -m[2] - DECK_Y, 0.15] for v in xs])
        Xc = pts @ cam.R.T + cam.t
        ok = Xc[:, 2] > 0.5
        if not ok.any():
            continue
        uv = cam.project(pts[ok]) * sc
        errs.append(float(np.min(np.linalg.norm(uv - [x, y], axis=1))))
    return float(np.median(errs)) if errs else None


def measure(track, video, t0, t1, n=32, L=25.0, W=20.0):
    frames = sample_frames(video, np.linspace(t0 + 0.5, t1 - 0.5, n))
    margins = (track.quality.get("bassin") or {}).get("marges_eau_m") or (1.0, 1.0, 0.3, 0.3)
    rows = []
    for t, fr, sc in frames:
        cam = track.camera_at(t)
        e = edge_error(cam, fr, L, W, sc, margins)
        mk = marker_error(cam, fr, sc, L, W, margins)
        j = iou(cam, fr, L, W, sc, margins)
        good = e <= GOOD_EDGE and (mk is None or mk <= GOOD_MARK)
        rows.append({"t": round(t, 1), "bord_px": round(e, 1), "plots_px": None if mk is None else round(mk, 1),
                     "plots_vus": int(len(fr.markers)), "iou": round(j, 3), "bonne": bool(good)})
    if not rows:
        return {"images": 0}
    b = [r["bord_px"] for r in rows]
    p = [r["plots_px"] for r in rows if r["plots_px"] is not None]
    return {"images": len(rows), "bonnes_pct": round(100 * sum(r["bonne"] for r in rows) / len(rows), 1),
            "bord_px_median": round(float(np.median(b)), 1), "plots_px_median": round(float(np.median(p)), 1) if p else None,
            "iou_median": round(float(np.median([r["iou"] for r in rows])), 3), "detail": rows}


def run_variant(job_dir: Path, video, variant: str, t0: float, t1: float, L=25.0, W=20.0):
    """Calcule la calibration d'une variante sur l'extrait [t0, t1] et ses mesures, en tâche de fond.
    Résultats : <dossier>/banc/<variante>.json (trajectoire) et <variante>_mesures.json."""
    key = f"{job_dir}:{variant}"
    if key in _RUNNING and _RUNNING[key].is_alive():
        return False
    out = job_dir / "banc"
    out.mkdir(exist_ok=True)
    state = out / f"{variant}_etat.json"

    def write(**kw):
        state.write_text(json.dumps(kw, ensure_ascii=False), encoding="utf-8")

    def work():
        from .autocalib import AutoCalibError, auto_calibrate_long
        from .calib_check import load_track
        from .world_fit import fit_track
        t_start = time.time()
        try:
            write(etat="calibration", pct=0, debut=t0, fin=t1)
            base_f = out / f"base_{int(t0)}_{int(t1)}.json"
            if base_f.exists():
                track = load_track(json.loads(base_f.read_text(encoding="utf-8")))
            else:
                track = auto_calibrate_long(video, t0, t1, L, W,
                                            progress=lambda p, m: write(etat="calibration", pct=p, message=m))
                base_f.write_text(json.dumps(track.to_dict()), encoding="utf-8")
            t_cal = time.time() - t_start
            q = {}
            if variant == "monde":
                write(etat="calage du bassin", pct=80)
                track, q = fit_track(track, video, L, W, t0, t1, n_frames=40)
            (out / f"{variant}.json").write_text(json.dumps(track.to_dict()), encoding="utf-8")
            write(etat="mesures", pct=90)
            res = measure(track, video, t0, t1, n=32, L=L, W=W)
            res.update({"variante": variant, "debut": t0, "fin": t1, "duree_calibration_s": round(t_cal, 1),
                        "duree_totale_s": round(time.time() - t_start, 1), "calage": q,
                        "camera_m": [round(float(v), 2) for v in np.asarray(track.center)]})
            (out / f"{variant}_mesures.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
            write(etat="fini", pct=100)
        except AutoCalibError as e:
            write(etat="échec", message=str(e))
        except Exception as e:  # noqa: BLE001
            import traceback
            write(etat="erreur", message=f"{e}", trace=traceback.format_exc()[-3000:])

    th = threading.Thread(target=work, daemon=True, name=f"banc-{variant}")
    _RUNNING[key] = th
    th.start()
    return True
