"""Banc d'essai de la calibration sur les VRAIES images d'un match (plan d'amélioration, étape A).

Mesures sans aucune annotation manuelle, calculées sur des images réparties dans un extrait :
  * bord_px   : écart médian entre le contour du bassin projeté et le bord de l'eau vu (image de 640 px) ;
  * plots_m   : écart médian (m, le long du bassin) entre les plots vus sur la plage et le repère réglementaire
                le plus proche de leur couleur ;
  * iou       : recouvrement plan d'eau projeté / plan d'eau vu ;
  * bonne     : image où bord_px ≤ 6 et (plots_m ≤ 0,5 ou aucun plot vu).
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
from .world_fit import _COLOR_X, DECK_Y, find_markers, goal_lines, sample_frames

GOOD_EDGE = 6.0
GOOD_MARK = 0.5          # m, le long du bassin
_RUNNING: dict[str, threading.Thread] = {}


def marker_error(cam, fr, sc, L=25.0, W=20.0, m=(1.0, 1.0, 0.3, 0.3), goals=None, details=None, cmap=None):
    """Écart (m) le long du bassin entre chaque plot vu et le repère réglementaire le plus proche de sa
    couleur. Le plot est ramené sur le plan horizontal de la plage : la distance du plot au bord (inconnue,
    plots posés plus ou moins loin de l'eau) ne compte pas, seule sa position le long du bassin."""
    obs = getattr(fr, "markers", None)
    if obs is None or not len(obs):
        return None
    errs = []
    for x, y, c in obs:
        g0, g1 = goals if goals is not None else (0.0, L)
        P = cam.backproject_to_height(np.array([x / sc, y / sc]), 0.15)
        # plot sur la plage, à moins de 3 m du bord d'eau (un panneau publicitaire sur le mur du fond retombe
        # bien plus loin quand on le ramène sur ce plan)
        far = W + m[3] - 0.5 <= P[1] <= W + m[3] + 2.0
        near = -m[2] - 2.0 <= P[1] <= -m[2] + 0.5
        # derrière une ligne de but il n'y a pas de repère du terrain (objets posés près des buts)
        if not np.all(np.isfinite(P)) or not (g0 - 0.7 < P[0] < g1 + 0.7) or not (far or near):
            continue
        from .world_fit import _cone_xs
        xs = np.array(_cone_xs(L, int(c), goals, cmap, ("far" if far else "near") if cmap else None) or [1e9])
        errs.append(float(np.min(np.abs(xs - P[0]))))
        if details is not None:
            details.append([round(float(x), 1), round(float(y), 1), int(c), round(float(P[0]), 2), round(errs[-1], 2)])
    if not errs:
        return None
    # Les détections à plus de 1,5 m de tout repère de leur couleur ne sont pas des plots (logo, objet posé
    # près du but) : écartées, à condition qu'au moins la moitié des détections soient retrouvées. Sinon
    # (calibration fausse, ou plots introuvables), l'écart brut est rendu : l'image comptera comme mauvaise.
    e = np.array(errs)
    ok = e <= 1.5
    if ok.sum() >= max(2, 0.5 * len(e)):
        return float(np.median(e[ok]))
    return float(np.median(e))


def measure(track, video, t0, t1, n=32, L=25.0, W=20.0):
    from .world_fit import track_k1
    frames = sample_frames(video, np.linspace(t0 + 0.5, t1 - 0.5, n), k1=track_k1(track))
    margins = (track.quality.get("bassin") or {}).get("marges_eau_m") or (1.0, 1.0, 0.3, 0.3)
    rows = []
    for t, fr, sc in frames:
        cam = track.camera_at(t)
        e = edge_error(cam, fr, L, W, sc, margins)
        dets = []
        cmap = ((track.quality or {}).get("bassin") or {}).get("plots_appris")
        mk = marker_error(cam, fr, sc, L, W, margins, goal_lines(track, L), dets, cmap=cmap)
        j = iou(cam, fr, L, W, sc, margins)
        good = e <= GOOD_EDGE and (mk is None or mk <= GOOD_MARK)
        # instant déclaré « non mesurable » par la calibration : aucune position n'y est publiée, il n'est
        # donc ni bon ni faux, mais compté à part (il doit rester rare)
        valid = bool(track.valid_at(t)) if hasattr(track, "valid_at") else True
        rows.append({"t": round(t, 1), "bord_px": round(e, 1), "plots_m": None if mk is None else round(mk, 2),
                     "plots_vus": int(len(fr.markers)), "plots": dets, "iou": round(j, 3), "bonne": bool(good),
                     "mesurable": valid})
    if not rows:
        return {"images": 0}
    b = [r["bord_px"] for r in rows]
    p = [r["plots_m"] for r in rows if r["plots_m"] is not None]
    meas = [r for r in rows if r["mesurable"]]
    return {"images": len(rows), "bonnes_pct": round(100 * sum(r["bonne"] for r in rows) / len(rows), 1),
            "bonnes_parmi_mesurables_pct": round(100 * sum(r["bonne"] for r in meas) / max(1, len(meas)), 1),
            "fausses_publiees": sum(1 for r in meas if not r["bonne"]),
            "non_mesurables_pct": round(100 * (len(rows) - len(meas)) / len(rows), 1),
            "bord_px_median": round(float(np.median(b)), 1), "plots_m_median": round(float(np.median(p)), 2) if p else None,
            "iou_median": round(float(np.median([r["iou"] for r in rows])), 3), "detail": rows}


def run_variant(job_dir: Path, video, variant: str, t0: float, t1: float, L=25.0, W=20.0, remeasure=False,
                center_hint=None):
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
            if remeasure and (out / f"{variant}.json").exists():
                track = load_track(json.loads((out / f"{variant}.json").read_text(encoding="utf-8")))
                old = json.loads((out / f"{variant}_mesures.json").read_text(encoding="utf-8")) \
                    if (out / f"{variant}_mesures.json").exists() else {}
                res = measure(track, video, t0, t1, n=32, L=L, W=W)
                res.update({k: old[k] for k in ("duree_calibration_s", "calage") if k in old})
                res.update({"variante": variant, "debut": t0, "fin": t1,
                            "camera_m": [round(float(v), 2) for v in np.asarray(track.center)]})
                (out / f"{variant}_mesures.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
                write(etat="fini", pct=100)
                return
            if variant == "cles":
                # R36 : images clés absolues depuis la géométrie du match, sans calibration de base
                from .world_fit import keyframe_calibrate
                if not isinstance(center_hint, dict) or "focal" not in center_hint:
                    raise RuntimeError("géométrie du match inconnue : caler d'abord un autre quart")
                write(etat="calibration", pct=5)
                track = keyframe_calibrate(video, L, W, center_hint, t0, t1,
                                           progress=lambda p, m: write(etat="calibration", pct=min(85, p), message=m))
                (out / f"{variant}.json").write_text(json.dumps(track.to_dict()), encoding="utf-8")
                write(etat="mesures", pct=90)
                res = measure(track, video, t0, t1, n=32, L=L, W=W)
                res.update({"variante": variant, "debut": t0, "fin": t1, "duree_calibration_s": round(time.time() - t_start, 1),
                            "duree_totale_s": round(time.time() - t_start, 1), "calage": track.check,
                            "geometrie": center_hint, "camera_m": [round(float(v), 2) for v in np.asarray(track.center)]})
                (out / f"{variant}_mesures.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
                write(etat="fini", pct=100)
                return
            base_f = out / f"base_{int(t0)}_{int(t1)}.json"
            if base_f.exists():
                track = load_track(json.loads(base_f.read_text(encoding="utf-8")))
            else:
                track = auto_calibrate_long(video, t0, t1, L, W,
                                            progress=lambda p, m: write(etat="calibration", pct=p, message=m))
                base_f.write_text(json.dumps(track.to_dict()), encoding="utf-8")
            t_cal = time.time() - t_start
            q = {}
            if variant in ("monde", "repare"):
                write(etat="calage du bassin", pct=80)
                mf = out / "monde.json"
                if variant == "repare" and mf.exists():
                    track = load_track(json.loads(mf.read_text(encoding="utf-8")))
                else:
                    track, q = fit_track(track, video, L, W, t0, t1, n_frames=40, center_hint=center_hint)
            if variant == "repare":
                from .world_fit import repair_track
                write(etat="réparation", pct=85)
                track, q2 = repair_track(track, video, L, W, t0, t1)
                q = {**q, "reparation": q2}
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
