"""Détecteur de ballon appris (R38) : YOLO11n (COCO, classe « sports ball ») exécuté avec onnxruntime.

Le détecteur par couleur ne voit le ballon que 13 à 25 % du temps sur le match réel (ballon petit, flou, tenu ou
caché par l'écume). Le réseau est lancé sur une fenêtre de 640 × 640 pixels à pleine résolution, centrée sur le
jeu (le ballon garde sa taille réelle à l'image, ce qui compte pour un si petit objet). Il complète le détecteur
par couleur : seulement là où celui-ci ne trouve rien. Les détections passent ensuite par les mêmes filtres
(hors de l'eau, immobiles, trajectoire physique).

Modèle : `models/yolo11n.onnx` à côté du logiciel (ou variable AQUAMETRIC_BALL_MODEL). Absent : rien ne change.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import numpy as np

SPORTS_BALL = 32
MODEL_URL = "https://huggingface.co/webnn/yolo11n/resolve/main/onnx/yolo11n.onnx"
_LOCK = threading.Lock()
_INSTANCE = None


def model_path() -> Path:
    env = os.environ.get("AQUAMETRIC_BALL_MODEL")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent / "models" / "yolo11n.onnx"


def get():
    """Détecteur partagé (None si le modèle ou onnxruntime manque, ou si désactivé)."""
    global _INSTANCE
    # R38 : essai sur le match réel (Q2, 40 images) : 2 détections, toutes deux fausses (plots de la plage). Le
    # modèle généraliste ne reconnaît pas le ballon de water-polo vu de loin : désactivé tant qu'il n'est pas
    # affiné sur nos images.
    if os.environ.get("AQUAMETRIC_BALL_YOLO", "0") != "1":
        return None
    with _LOCK:
        if _INSTANCE is None:
            p = model_path()
            try:
                _INSTANCE = YoloBall(p) if p.exists() else False
            except Exception:  # noqa: BLE001 - modèle illisible : on garde le détecteur par couleur seul
                _INSTANCE = False
        return _INSTANCE or None


class YoloBall:
    def __init__(self, path, conf=0.10, session=None):
        if session is None:
            import onnxruntime as ort
            so = ort.SessionOptions()
            so.intra_op_num_threads = 2
            session = ort.InferenceSession(str(path), sess_options=so, providers=["CPUExecutionProvider"])
        self.sess = session
        inp = self.sess.get_inputs()[0]
        self.inp = inp.name
        shp = inp.shape
        self.size = int(shp[2]) if isinstance(shp[2], int) else 640
        self.conf = float(conf)

    def detect(self, frame_bgr, center_uv=None, max_n=3):
        """Ballons dans une fenêtre de taille `size` centrée sur center_uv (pixels de l'image entière).
        Renvoie [(u, v, rayon_px, score)]."""
        h, w = frame_bgr.shape[:2]
        S = self.size
        cu, cv_ = center_uv if center_uv is not None else (w / 2, h / 2)
        x0 = int(min(max(cu - S / 2, 0), max(w - S, 0)))
        y0 = int(min(max(cv_ - S / 2, 0), max(h - S, 0)))
        crop = frame_bgr[y0:y0 + S, x0:x0 + S]
        ch, cw = crop.shape[:2]
        if ch < S or cw < S:                      # image plus petite que la fenêtre : on complète
            pad = np.full((S, S, 3), 114, np.uint8)
            pad[:ch, :cw] = crop
            crop = pad
        blob = crop[:, :, ::-1].astype(np.float32).transpose(2, 0, 1)[None] / 255.0
        out = self.sess.run(None, {self.inp: blob})[0]
        out = np.asarray(out)[0]                  # (84, N) : cx, cy, w, h, 80 classes
        if out.shape[0] < 4 + SPORTS_BALL + 1 and out.shape[1] >= 4 + SPORTS_BALL + 1:
            out = out.T
        sc = out[4 + SPORTS_BALL]
        keep = np.where(sc >= self.conf)[0]
        if not len(keep):
            return []
        keep = keep[np.argsort(-sc[keep])]
        res = []
        for i in keep:
            cx, cy, bw, bh = out[0, i], out[1, i], out[2, i], out[3, i]
            if cx >= cw or cy >= ch:
                continue                          # dans la zone complétée
            if max(bw, bh) > 0.12 * S:            # trop gros pour le ballon vu par cette caméra
                continue
            u, v = float(cx + x0), float(cy + y0)
            if any((u - a) ** 2 + (v - b) ** 2 < 100 for a, b, _, _ in res):
                continue
            res.append((u, v, float(max(bw, bh) / 2), float(sc[i])))
            if len(res) >= max_n:
                break
        return res
