"""P2-317 : tir contré par une défenseuse de champ.

``classify_flights`` classait tout vol capté par une joueuse de champ adverse en « perte/interception », même un tir
lancé à 60 km/h droit sur le but et arrêté à 1,5 m de la tireuse par le bras d'une défenseuse : tirs sous-comptés et
contres comptés comme pertes de balle. Un tel vol est un « tir » (``contre`` vrai, jamais cadré, « vers » = la
défenseuse) ; une passe interceptée reste une interception."""
import numpy as np

from tracking3d.ball3d import Flight, classify_flights
from tracking3d.config import Config

FPS = 25.0


def _setup():
    cfg = Config()
    L, W = cfg.pool.length, cfg.pool.width
    gx = L if cfg.team_a.defends_left_goal else 0.0
    sgn = -1.0 if gx == L else 1.0
    players = {
        1: {"team": "A", "cls": "A", "label": "A5"},
        2: {"team": "A", "cls": "A", "label": "A3"},
        3: {"team": "B", "cls": "B", "label": "B4"},     # défenseuse de champ
        4: {"team": "B", "cls": "GK", "label": "GB"},
    }
    return cfg, L, W, gx, sgn, players


def _aimed(start, target, kmh):
    """Vitesse initiale (sans gravité ni traînée corrigées finement) d'un lancer tendu vers ``target``."""
    d = np.asarray(target, float) - np.asarray(start, float)
    v = d / np.linalg.norm(d) * kmh / 3.6
    t = np.linalg.norm(d[:2]) / np.linalg.norm(v[:2])
    v[2] += 0.5 * 9.81 * t * 1.1      # compense la chute
    return v


def _flight(start, v0, frames, frm, to):
    return Flight(20, 20 + frames, np.asarray(start, float), v0, 0.5, from_player=frm, to_player=to)


def _events(cfg, flights, players):
    return classify_flights(flights, players, cfg, FPS)


def test_shot_blocked_by_field_defender_is_a_blocked_shot():
    cfg, L, W, gx, sgn, players = _setup()
    start = (gx + sgn * 6.0, W / 2 + 1.0, 1.1)
    v0 = _aimed(start, (gx, W / 2 - 0.5, 0.6), 60.0)
    ev = _events(cfg, [_flight(start, v0, 2, 1, 3)], players)[0]
    assert ev["type"] == "tir"
    assert ev["contre"] is True
    assert ev["cadre"] is False
    assert ev["vers"] == 3


def test_intercepted_passes_stay_interceptions():
    cfg, L, W, gx, sgn, players = _setup()
    # passe latérale (parallèle au but) interceptée
    s1 = (gx + sgn * 6.0, W / 2 - 4.0, 1.0)
    lat = _flight(s1, _aimed(s1, (gx + sgn * 6.0, W / 2 + 4.0, 1.0), 40.0), 8, 1, 3)
    # passe lobée lente vers la pointe interceptée
    s2 = (gx + sgn * 7.0, W / 2 + 3.0, 1.0)
    v2 = np.array([-sgn * 6.0, -3.0, 4.0])                     # ~27 km/h, en cloche vers le but
    lob = _flight(s2, v2, 10, 1, 3)
    # tir de loin (15 m) intercepté : trop loin pour un contre
    s3 = (gx + sgn * 15.0, W / 2, 1.1)
    far = _flight(s3, _aimed(s3, (gx, W / 2, 0.8), 70.0), 3, 1, 3)
    evs = _events(cfg, [lat, lob, far], players)
    assert [e["type"] for e in evs] == ["perte/interception"] * 3
    assert not any(e["contre"] for e in evs)


def test_goalkeeper_save_and_completed_pass_unchanged():
    cfg, L, W, gx, sgn, players = _setup()
    start = (gx + sgn * 6.0, W / 2 + 1.0, 1.1)
    v0 = _aimed(start, (gx, W / 2 - 0.5, 0.6), 60.0)
    saved = _flight(start, v0, 8, 1, 4)
    to_mate = _flight(start, v0, 2, 1, 2)
    evs = _events(cfg, [saved, to_mate], players)
    assert [e["type"] for e in evs] == ["tir", "passe"]
    assert [e["contre"] for e in evs] == [False, False]


def test_fusion_labels_blocked_shot_and_never_on_target():
    from tracking3d.fusion import fuse
    ev = {"type": "tir", "t_debut_s": 12.0, "equipe": "A", "de": "A5", "vers": "B4", "cadre": True, "contre": True}
    res = fuse([ev], [], auto_align=False)
    row = res["events"][0]
    assert row["famille"] == "shot"
    assert row["type"] in ("Tir bloqué", "Tir contré")
    assert row["cadre"] is False
    assert res["totals"]  # le tir contré reste compté parmi les tirs
