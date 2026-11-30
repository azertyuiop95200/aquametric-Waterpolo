"""Modèle de bassin World Aquatics + passage image -> mètres.

Repère bassin (mètres) :
  x : sens de la longueur, 0 = ligne de but GAUCHE (vue caméra), L = ligne de but DROITE
  y : largeur, 0 = côté caméra (bord proche), W = bord opposé (table officielle / plots)
Les buts sont centrés en y = W/2, largeur 3 m.

Lignes réglementaires (World Aquatics, règles en vigueur depuis 2019) :
  ligne de but (blanche), 2 m (rouge), 5 m (jaune, penalty), 6 m (verte), milieu (blanche).
Dimensions : 30 x 20 m (hommes), 25 x 20 m (femmes) ; minimum autorisé 20 x 10 m.
"""
from dataclasses import dataclass
from math import atan2, degrees, hypot

import numpy as np

GOAL_WIDTH = 3.0
LINES = {'2m': 2.0, '5m': 5.0, '6m': 6.0}


@dataclass(frozen=True)
class Pool:
    length: float = 25.0
    width: float = 20.0

    @classmethod
    def for_category(cls, category):
        return {'femmes': cls(25.0, 20.0), 'hommes': cls(30.0, 20.0)}.get(category, cls())

    @property
    def goals(self):
        return {'gauche': (0.0, self.width / 2), 'droite': (self.length, self.width / 2)}

    def inside(self, x, y, margin=0.5):
        return -margin <= x <= self.length + margin and -margin <= y <= self.width + margin

    def distance_to_goal(self, x, y, goal):
        gx, gy = self.goals[goal]
        return hypot(x - gx, y - gy)

    def shot_angle(self, x, y, goal):
        """Angle (degrés) entre l'axe du but et la tireuse : 0 = plein axe."""
        gx, gy = self.goals[goal]
        return abs(degrees(atan2(y - gy, abs(x - gx) + 1e-9)))

    def depth_from_goal(self, x, goal):
        return x if goal == 'gauche' else self.length - x

    def shot_zone(self, x, y, goal):
        """Zones de tir lisibles par un entraîneur (6 zones)."""
        d = self.depth_from_goal(x, goal)
        lateral = abs(y - self.width / 2)
        if d <= 2.0:
            return '0-2 m'
        if d <= 5.0:
            return '2-5 m axe' if lateral <= 3.0 else '2-5 m aile'
        if d <= 8.0:
            return '5-8 m axe' if lateral <= 4.0 else '5-8 m aile'
        return '+8 m'

    def area(self, x, goal):
        """Bande longitudinale relative au but attaqué."""
        d = self.depth_from_goal(x, goal)
        for name, v in (('0-2 m', 2.0), ('2-5 m', 5.0), ('5-6 m', 6.0)):
            if d <= v:
                return name
        return '6 m - milieu' if d <= self.length / 2 else 'demi-terrain défensif'


SHOT_ZONES = ['0-2 m', '2-5 m axe', '2-5 m aile', '5-8 m axe', '5-8 m aile', '+8 m']


def fit_homography(image_points, pool_points):
    """>= 4 correspondances non colinéaires. Renvoie H (image -> bassin) et l'erreur moyenne (m)."""
    import cv2
    a = np.asarray(image_points, np.float64).reshape(-1, 2)
    b = np.asarray(pool_points, np.float64).reshape(-1, 2)
    if len(a) < 4 or len(a) != len(b):
        raise ValueError('Au moins 4 correspondances image/bassin requises.')
    H, _ = cv2.findHomography(a, b, 0 if len(a) == 4 else cv2.RANSAC, 0.5)
    if H is None:
        raise ValueError('Calibration impossible (points colinéaires ?).')
    err = float(np.mean(np.linalg.norm(apply_h(H, a) - b, axis=1)))
    return H, err


def apply_h(H, pts):
    p = np.asarray(pts, np.float64).reshape(-1, 2)
    q = np.c_[p, np.ones(len(p))] @ np.asarray(H, np.float64).T
    return q[:, :2] / q[:, 2:3]
