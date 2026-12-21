"""Configuration du pipeline AquaMetric (tracking water-polo).

Repère piscine (mètres), main droite, vu depuis la caméra :
  - origine = coin du terrain de jeu le plus proche de la caméra, à GAUCHE de l'image
  - X le long du bord proche, vers la droite (longueur du terrain, 0 -> L)
  - Y vers le bord opposé, en s'éloignant de la caméra (largeur, 0 -> W)
  - Z vers le haut, Z = 0 à la surface de l'eau
Les buts sont donc en X = 0 (but gauche) et X = L (but droit), centrés en Y = W/2.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path


@dataclass
class PoolConfig:
    length: float = 25.0          # féminines : 25 m max (hommes : 30 m)
    width: float = 20.0
    goal_width: float = 3.0
    goal_height: float = 0.9      # au-dessus de l'eau
    lines: tuple = (2.0, 5.0, 6.0)  # lignes 2 m, 5 m, 6 m depuis chaque ligne de but


@dataclass
class ColorRange:
    """Plage HSV OpenCV (H 0-179, S 0-255, V 0-255). Plusieurs plages possibles (rouge)."""
    ranges: list = field(default_factory=list)  # [[hmin,smin,vmin,hmax,smax,vmax], ...]


@dataclass
class TeamConfig:
    name: str = "Blancs"
    label: str = "P"              # préfixe affiché (P1, P2... / D1, D2...)
    cap: ColorRange = field(default_factory=ColorRange)
    defends_left_goal: bool = True  # au début de la période analysée


@dataclass
class Config:
    pool: PoolConfig = field(default_factory=PoolConfig)
    team_a: TeamConfig = field(default_factory=lambda: TeamConfig(
        "Blancs", "P", ColorRange([[0, 0, 185, 179, 60, 255]]), True))
    team_b: TeamConfig = field(default_factory=lambda: TeamConfig(
        "Bleus", "D", ColorRange([[100, 120, 60, 128, 255, 255]]), False))
    goalkeeper_cap: ColorRange = field(default_factory=lambda: ColorRange(
        [[0, 140, 90, 6, 255, 255], [166, 130, 90, 179, 255, 255]]))
    ball: ColorRange = field(default_factory=lambda: ColorRange([[18, 110, 120, 34, 255, 255]]))

    cap_radius_m: float = 0.11    # rayon apparent d'un bonnet (tête)
    cap_height_m: float = 0.20    # hauteur du centre du bonnet au-dessus de l'eau
    ball_radius_m: float = 0.11   # ballon taille 4 (féminines) ~0.21 m de diamètre
    hand_height_m: float = 0.45   # hauteur du ballon tenu en main
    size_tolerance: tuple = (0.45, 2.3)  # rayon observé / rayon attendu acceptés

    # tracking joueurs
    gate_m: float = 1.6           # distance max d'association (m)
    confirm_hits: int = 4
    max_lost_s: float = 2.0
    stitch_max_gap_s: float = 10.0    # R37 : Q1 réel, pistes de 11 s en médiane (pertes sous les éclaboussures)
    max_speed_ms: float = 2.6     # vitesse de nage max plausible
    max_players_per_team: int = 7

    # ballon
    possession_radius_m: float = 1.1
    min_flight_frames: int = 4
    max_flight_s: float = 3.5        # R29 : au-delà, pas un vol (découpé aux trous d'observation)

    # numéros
    ocr_every_n_frames: int = 6
    ocr_min_cap_radius_px: float = 7.0
    roster_numbers: tuple = tuple(range(1, 15))

    # caméra
    track_camera_motion: bool = False

    # Changement de côté à la mi-temps (P1-97) : instant VIDÉO (s, dans le fichier source) de la mi-temps. Après cet
    # instant, le but défendu par chaque équipe est inversé pour les zones / moitié offensive. None = inconnu : le côté
    # du début du segment est gardé, et le résumé le dit si le segment est assez long pour contenir la mi-temps.
    halftime_s: float | None = None

    # vitesse (R27) : cadence d'analyse et parallélisme. 30 images/s suffisent au suivi (nage
    # <= 2,6 m/s : < 9 cm entre deux images) et aux vols de ballon (4 images = 0,13 s).
    analysis_fps: float = 30.0      # 0 = toutes les images de la vidéo
    # P0-887 : profil de réglages. "site" = filtres et classement des actions mesurés sur le banc synthétique à vérité
    # connue ; "local" = R33 à R80 (logiciel local), réglés sur un vrai match filmé du bord : bonnets blancs séparés de
    # l'écume, possession à la distance au sol, mouvements directs du ballon, équipe qui a le ballon avant / après, buts
    # au son, feuille officielle… Moins justes que "site" sur le banc : à départager sur une vraie vidéo annotée.
    profil: str = "site"
    caps_every: int = 1             # R52 : bonnets cherchés 1 image sur n (les autres : ballon seul)
    full_every: int = 1             # R50 : 1 image complète sur n ; les autres : bonnets cherchés autour des joueuses suivies
    detect_workers: int = 0         # 0 = automatique (cœurs du processeur - 1, max 8)
    ocr_workers: int = 0            # 0 = automatique (moitié des cœurs, max 4)
    ocr_every_s: float = 0.5        # R28 : lecture du numéro toutes les 0,5 s par piste tant qu'il n'est pas confirmé
    ocr_backoff_after: int = 40     # après 40 essais (20 s) sans numéro confirmé…
    ocr_backoff_every_s: float = 2.0    # … un essai toutes les 2 s seulement (bonnet lointain, illisible)
    ocr_settled_reads: int = 4      # numéro confirmé = 4 dernières lectures identiques
    ocr_max_per_frame: int = 4      # au plus 4 lectures (processus Tesseract) par image analysée
    warmup_samples: int = 16        # images réparties pour repérer les objets jaunes fixes

    def save(self, path):
        Path(path).write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def load(path) -> "Config":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        cfg = Config()
        cfg.pool = PoolConfig(**{**asdict(cfg.pool), **d.get("pool", {})})
        for key in ("team_a", "team_b"):
            if key in d:
                t = d[key]
                setattr(cfg, key, TeamConfig(t["name"], t["label"], ColorRange(t["cap"]["ranges"]),
                                             t.get("defends_left_goal", key == "team_a")))
        for key in ("goalkeeper_cap", "ball"):
            if key in d:
                setattr(cfg, key, ColorRange(d[key]["ranges"]))
        for k, v in d.items():
            if k not in ("pool", "team_a", "team_b", "goalkeeper_cap", "ball") and hasattr(cfg, k):
                setattr(cfg, k, tuple(v) if isinstance(v, list) else v)
        return cfg
