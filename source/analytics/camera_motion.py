"""Compensation du mouvement de caméra (panoramique / zoom depuis un point fixe).

Une caméra qui pivote sur elle-même (cas des captations depuis la tribune) relie deux
images par une homographie valable pour TOUTE la scène. On l'estime sur les zones
texturées hors de l'eau (panneaux, tribune, plots), puis on la compose avec UNE
calibration manuelle (4 points cliqués sur une image clé) :

    H_bassin<-image_t = H_bassin<-image_clé · H_clé<-t

Sans cela, toute statistique spatiale (zones, distances, vitesses) est fausse dès que
la caméra bouge : c'était le verrou principal du pipeline R1-R7.
"""
import cv2
import numpy as np

VERSION = 'camera-rotation-homography-v1'


def static_mask(frame):
    """Masque des pixels hors eau (on évite l'eau : texture qui bouge seule)."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    water = cv2.inRange(hsv, (65, 30, 40), (135, 255, 255))
    water = cv2.dilate(water, np.ones((15, 15), np.uint8))
    return cv2.bitwise_not(water)


class CameraMotion:
    def __init__(self, key_frame, H_pool_from_key, *, n_features=2500, min_inliers=40):
        self.orb = cv2.ORB_create(n_features)
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        self.min_inliers = min_inliers
        self.key = self._features(key_frame)
        self.H_pool_from_key = np.asarray(H_pool_from_key, np.float64)
        self.prev = self.key
        self.H_key_from_prev = np.eye(3)

    def _features(self, frame):
        g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        kp, des = self.orb.detectAndCompute(g, static_mask(frame))
        return kp, des

    def _match(self, a, b):
        """Homographie b -> a."""
        (ka, da), (kb, db) = a, b
        if da is None or db is None or len(ka) < 8 or len(kb) < 8:
            return None, 0
        m = self.matcher.match(db, da)
        if len(m) < 8:
            return None, 0
        src = np.float32([kb[x.queryIdx].pt for x in m])
        dst = np.float32([ka[x.trainIdx].pt for x in m])
        H, inl = cv2.findHomography(src, dst, cv2.RANSAC, 3.0)
        n = int(inl.sum()) if inl is not None else 0
        return (H, n) if H is not None else (None, 0)

    def update(self, frame):
        """Renvoie (H_bassin<-image, qualité) ; qualité 'directe', 'chaînée' ou None (perdu)."""
        cur = self._features(frame)
        H, n = self._match(self.key, cur)          # ré-ancrage direct sur l'image clé
        if H is not None and n >= self.min_inliers:
            self.prev, self.H_key_from_prev = cur, H
            return self.H_pool_from_key @ H, dict(mode='directe', inliers=n)
        H, n = self._match(self.prev, cur)         # sinon chaînage image à image
        if H is not None and n >= self.min_inliers:
            self.H_key_from_prev = self.H_key_from_prev @ H
            self.prev = cur
            return self.H_pool_from_key @ self.H_key_from_prev, dict(mode='chaînée', inliers=n)
        return None, dict(mode=None, inliers=n)
