"""Attribution d'équipe par couleur de bonnet (k-moyennes en Lab sur tout le match).

Le détecteur R7 classe les bonnets par seuils fixes (cap_dark / cap_light / cap_red) ;
sur les images de contrôle 'cap_red' capte surtout la peau et les bras (8-9 par image
alors qu'il n'y a que 2 gardiennes) : ces classes ne peuvent pas servir d'équipe.
Ici on apprend 2 couleurs dominantes sur l'ensemble des têtes candidates du match.
"""
import cv2
import numpy as np


def cap_colour(frame, x, y, r=None):
    h, w = frame.shape[:2]
    r = r or max(3, round(6 * h / 720))
    cx, cy = int(x * w), int(y * h)
    patch = frame[max(0, cy - r):cy + r + 1, max(0, cx - r):cx + r + 1]
    if patch.size == 0:
        return None
    lab = cv2.cvtColor(patch, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)
    return np.median(lab, axis=0)


def fit_team_colours(samples, k=2):
    """samples : liste de vecteurs Lab. Renvoie centres + séparation (distance / dispersion)."""
    X = np.asarray([s for s in samples if s is not None], np.float32)
    if len(X) < 2 * k:
        raise ValueError('Pas assez de têtes pour apprendre les couleurs d\'équipe.')
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_MAX_ITER, 50, .1)
    _, labels, centres = cv2.kmeans(X, k, None, crit, 8, cv2.KMEANS_PP_CENTERS)
    labels = labels.ravel()
    spread = np.mean([np.linalg.norm(X[labels == i] - centres[i], axis=1).mean() for i in range(k)])
    gap = min(np.linalg.norm(centres[i] - centres[j]) for i in range(k) for j in range(i + 1, k))
    order = np.argsort(centres[:, 0])          # équipe 0 = bonnet le plus foncé
    return dict(centres=centres[order], separation=float(gap / (spread + 1e-6)), sizes=[int((labels == i).sum()) for i in order])


def assign(colour, model, max_ratio=0.8):
    """Renvoie (indice équipe, confiance) ; None si ambigu."""
    if colour is None:
        return None, 0.0
    d = np.linalg.norm(model['centres'] - colour, axis=1)
    i = int(np.argmin(d))
    s = np.sort(d)
    ratio = s[0] / (s[1] + 1e-6)
    return (i if ratio <= max_ratio else None), float(1 - ratio)
