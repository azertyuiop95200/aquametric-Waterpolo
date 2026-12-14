"""Correction de la hauteur de la tête au-dessus de l'eau (P0-10 e).

Le suivi projette le centre de la tête détectée sur le PLAN DE L'EAU par l'homographie de calibration. Or ce point
est à quelques centimètres au-dessus de l'eau : vu par une caméra placée à H_c mètres de haut, sa projection sur le
plan tombe TROP LOIN de la caméra, d'un facteur H_c / (H_c − h) (triangles semblables). À 20 m d'une caméra à 5 m
de haut, une tête à 0,12 m décale la position d'environ 0,5 m.

On retrouve la caméra à partir de l'homographie seule (méthode de Zhang à une vue, hypothèses usuelles : pixels
carrés, centre optique au milieu de l'image), puis on ramène chaque point vers le pied de la caméra.
Si la caméra n'est pas retrouvable de façon vraisemblable (image recadrée, focale incohérente, hauteur hors de
1–40 m…), AUCUNE correction n'est appliquée et la raison est écrite dans la qualité du suivi : on ne devine pas.
"""
import numpy as np

# Centre de la tête visible au-dessus de l'eau (bonnet) : hypothèse de modélisation, écrite dans la qualité.
DEFAULT_HEAD_HEIGHT_M = 0.12
MIN_CAMERA_HEIGHT_M, MAX_CAMERA_HEIGHT_M = 1.0, 40.0
MAX_NORM_MISMATCH = 0.15



def _fr(v, spec='g'):
    """Nombre à la française dans les messages (passage 188) : « 12,5 s », pas « 12.5 s »."""
    return format(v, spec).replace('.', ',')

def camera_from_homography(H_img_to_pool, image_size, pool_center=(12.5, 10.0), pixel_aspect=1.0):
    """Caméra retrouvée depuis l'homographie image -> bassin. Renvoie (caméra, None) ou (None, raison).

    caméra = {"pied": (x, y) en mètres dans le repère du bassin, "hauteur_m": float, "focale_px": float}.
    ``pixel_aspect`` (P1-411) : rapport d'aspect des pixels stockés (4/3 pour un HDV 1440×1080). Le modèle suppose
    des pixels carrés : les x image sont d'abord étirés de ce rapport (focale rendue en pixels carrés)."""
    w, h = image_size
    try:
        aspect = float(pixel_aspect or 1.0)
    except (TypeError, ValueError):
        aspect = 1.0
    if not np.isfinite(aspect) or aspect <= 0:
        aspect = 1.0
    try:
        H_sq = np.asarray(H_img_to_pool, np.float64) @ np.diag([1.0 / aspect, 1.0, 1.0])
        w = w * aspect
        G = np.linalg.inv(H_sq)
    except np.linalg.LinAlgError:
        return None, "homographie non inversible"
    s = 1.0 / max(w, h)
    A = np.array([[s, 0, -s * w / 2.0], [0, s, -s * h / 2.0], [0, 0, 1.0]]) @ G
    g1, g2, g3 = A[:, 0], A[:, 1], A[:, 2]
    # Contraintes r1 ⟂ r2 et |r1| = |r2| avec K = diag(f, f, 1) : a·(1/f²) + b = 0, résolues en moindres carrés.
    a = np.array([g1[0] * g2[0] + g1[1] * g2[1], g1[0] ** 2 + g1[1] ** 2 - g2[0] ** 2 - g2[1] ** 2])
    b = np.array([g1[2] * g2[2], g1[2] ** 2 - g2[2] ** 2])
    denom = float(a @ a)
    if denom < 1e-18:
        return None, "focale non estimable (vue de face)"
    inv_f2 = -float(a @ b) / denom
    if not np.isfinite(inv_f2) or inv_f2 <= 0:
        return None, "focale non estimable (image recadrée ou repères imprécis)"
    f = 1.0 / np.sqrt(inv_f2)
    Kinv = np.diag([1.0 / f, 1.0 / f, 1.0])
    a1, a2, a3 = Kinv @ g1, Kinv @ g2, Kinv @ g3
    n1, n2 = np.linalg.norm(a1), np.linalg.norm(a2)
    if abs(n1 - n2) / ((n1 + n2) / 2.0) > MAX_NORM_MISMATCH:
        return None, "homographie incompatible avec une caméra simple (image recadrée ou déformée ?)"
    lam = 2.0 / (n1 + n2)
    for sign in (1.0, -1.0):
        r1, r2, t = sign * lam * a1, sign * lam * a2, sign * lam * a3
        U, _, Vt = np.linalg.svd(np.c_[r1, r2, np.cross(r1, r2)])
        R = U @ Vt
        depth = (R[:, 0] * pool_center[0] + R[:, 1] * pool_center[1] + t)[2]
        if depth > 0:
            break
    else:
        return None, "bassin derrière la caméra"
    C = -R.T @ t
    height = abs(float(C[2]))
    if not MIN_CAMERA_HEIGHT_M <= height <= MAX_CAMERA_HEIGHT_M:
        return None, f"hauteur de caméra invraisemblable ({_fr(height, '.1f')} m)"
    return {"pied": (float(C[0]), float(C[1])), "hauteur_m": height, "focale_px": float(f / s)}, None


def correct_points(xy, camera, head_height_m):
    """Ramène des positions projetées sur le plan de l'eau vers le pied de la caméra (tête à ``head_height_m``)."""
    p = np.asarray(xy, np.float64).reshape(-1, 2)
    if not len(p) or not camera or head_height_m <= 0:
        return p
    foot = np.asarray(camera["pied"], np.float64)
    k = (camera["hauteur_m"] - head_height_m) / camera["hauteur_m"]
    return foot + (p - foot) * k


def describe(camera, reason, head_height_m):
    """Ligne lisible pour la qualité du suivi."""
    if camera:
        x, y = camera["pied"]
        return (f"appliquée : centre de la tête supposé à {_fr(head_height_m, '.2f')} m au-dessus de l'eau, caméra estimée à "
                f"{_fr(camera['hauteur_m'], '.1f')} m de haut au-dessus du point ({_fr(x, '.1f')} ; {_fr(y, '.1f')}) m du bassin")
    return f"non appliquée : {reason} (positions projetées sur le plan de l'eau, légèrement trop loin de la caméra)"
