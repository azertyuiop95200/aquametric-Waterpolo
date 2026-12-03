"""Section tactique (tracking3d/tactics.py + tactics_viz.py) et briques de la calibration automatique.

Les matchs sont simulés avec une vérité connue (formations, défenses, situations), puis bruités
comme un suivi vidéo (0,5 m) : on vérifie que l'analyse retrouve ce qui a été simulé.
"""
import csv
import json

import numpy as np
from scipy.spatial.transform import Rotation as Rot

from tracking3d.tactics import FORMATIONS, analyze, classify_defense, classify_formation, run_on_results

L, W, HZ = 25.0, 20.0, 5


def _world(d, y, goal):
    return (L - d, W / 2 - y) if goal == 1 else (d, W / 2 + y)


def _write_match(tmp_path, segments, noise=0.5, seed=0, with_ball=False):
    rng = np.random.default_rng(seed)
    A, B, GA, GB = list(range(1, 7)), list(range(11, 17)), 7, 17
    lab = {**{p: f"P{p}" for p in A}, **{p: f"D{p - 10}" for p in B}, GA: "GP", GB: "GD"}
    rows, truth, ball, k = [], [], [], 0
    for dur, att, fname, dfun, sit in segments:
        goal = 1 if att == "A" else 0
        base = [np.array(v) + rng.normal(0, 0.3, 2) for v in FORMATIONS[fname].values()]
        atts, defs = (A, B) if att == "A" else (B, A)
        ta, td = ("Clairs", "Foncés") if att == "A" else ("Foncés", "Clairs")
        for i in range(int(dur * HZ)):
            wob = [b + 0.3 * np.array([np.sin(0.7 * i / HZ + j), np.cos(0.5 * i / HZ + j)]) for j, b in enumerate(base)]
            dd = dfun(wob, rng)
            for pid, p in zip(atts, wob):
                x, y = _world(*p, goal)
                rows.append([k, k / HZ, pid, lab[pid], ta, x + rng.normal(0, noise), y + rng.normal(0, noise), 0.2])
            for pid, p in zip(defs, dd):
                x, y = _world(*p, goal)
                rows.append([k, k / HZ, pid, lab[pid], td, x + rng.normal(0, noise), y + rng.normal(0, noise), 0.2])
            if len(dd) == 5:            # 6e défenseuse exclue, hors de la moitié défendue
                rows.append([k, k / HZ, defs[5], lab[defs[5]], td, L / 2 - 3 if goal == 1 else L / 2 + 3, 0.5, 0.2])
            rows.append([k, k / HZ, GA, "GP", "Clairs", 0.5, W / 2, 0.2])
            rows.append([k, k / HZ, GB, "GD", "Foncés", L - 0.5, W / 2, 0.2])
            if with_ball:
                x, y = _world(*wob[(i // 10) % 6], goal)
                ball.append([k, k / HZ, 0, 0, x, y, 0, "possession", lab[atts[(i // 10) % 6]]])
            truth.append((k / HZ, att, fname, dfun.__name__, sit))
            k += 1
    with open(tmp_path / "trajectoires.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "t_s", "id", "joueuse", "equipe", "x_m", "y_m", "z_m"])
        w.writerows(rows)
    with open(tmp_path / "joueuses.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["id", "joueuse", "equipe", "numero"])
        for p in A + [GA]:
            w.writerow([p, lab[p], "Clairs", ""])
        for p in B + [GB]:
            w.writerow([p, lab[p], "Foncés", ""])
    if with_ball:
        with open(tmp_path / "ballon.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["frame", "t_s", "u_px", "v_px", "x_m", "y_m", "z_m", "etat", "porteuse"])
            w.writerows(ball)
    (tmp_path / "resume.json").write_text("{}")
    return truth


def press(att, rng):
    return [a + np.array([-0.9, 0.0]) + rng.normal(0, .2, 2) for a in att]


def brescia(att, rng):
    d = press(att, rng)
    cf = att[0]
    d[0] = cf + np.array([-0.2, -1.1])
    d[5] = cf + np.array([0.1, 1.1])
    d[3] = (att[3] + att[5]) / 2 + [-1.5, 0]
    d[4] = (att[4] + att[5]) / 2 + [-1.5, 0]
    return d


def box5(att, rng):
    return [np.array(p) + rng.normal(0, .3, 2) for p in [(1.5, -1.8), (1.5, 1.8), (3.5, -3.0), (3.5, 3.0), (4.5, 0)]]


SEGMENTS = [(20, "A", "3-3", press, "attaque placée"),
            (20, "B", "arc (parapluie)", brescia, "attaque placée"),
            (15, "A", "4-2", box5, "supériorité (6c5)")]


def test_formation_and_defense_classifiers_on_exact_templates():
    att = np.array(list(FORMATIONS["3-3"].values()))
    name, cost, roles, _ = classify_formation(att)
    assert name == "3-3" and cost < 0.3 and roles[0] == "avant-centre"
    rng = np.random.default_rng(0)
    assert classify_defense(att, np.array(press(list(att), rng)))[0].startswith("pressing")
    assert "Brescia" in classify_defense(att, np.array(brescia(list(att), rng)))[0]
    assert classify_defense(np.array(list(FORMATIONS["4-2"].values())), np.array(box5(None, rng)), man_down=True)[0].startswith("infériorité")


def test_simulated_match_is_recovered(tmp_path):
    truth = _write_match(tmp_path, SEGMENTS, noise=0.5)
    r = analyze(tmp_path)
    tl = r["chronologie"]
    ok_sit = ok_form = n = 0
    for t, att, fname, _, sit in truth:
        seg = [s for s in tl if s["debut_s"] <= t < s["fin_s"]]
        n += 1
        if seg:
            ok_sit += seg[0]["situation"] == sit and seg[0]["attaque"] == ("Clairs" if att == "A" else "Foncés")
            ok_form += seg[0]["formation"] == fname
    assert ok_sit / n >= 0.75 and ok_form / n >= 0.75, (ok_sit / n, ok_form / n)
    clairs, fonces = r["equipes"]["Clairs"], r["equipes"]["Foncés"]
    assert {f["formation"] for f in clairs["formations_offensives"][:3]} >= {"3-3", "4-2"}
    assert fonces["systemes_defensifs"][0]["systeme"].startswith(("pressing", "infériorité"))
    assert any("Brescia" in d["systeme"] for d in clairs["systemes_defensifs"][:2])
    roles = {p["joueuse"]: p["poste_principal"] for p in clairs["postes_offensifs"]}
    assert roles.get("P1") == "avant-centre" and roles.get("P6") == "arrière"


def test_report_contains_3d_sequences_and_maps(tmp_path):
    _write_match(tmp_path, SEGMENTS, noise=0.4, with_ball=True)
    r = run_on_results(tmp_path)
    html = (tmp_path / "rapport_tactique.html").read_text(encoding="utf-8")
    assert html.count('class="v3d" data-v3d=') >= 3          # séquences parlantes rejouées en 3D
    assert "placement en attaque placée" in html and "placement défensif" in html
    assert "côté du ballon" in html
    data = json.loads((tmp_path / "tactique.json").read_text(encoding="utf-8"))
    assert "_viz" not in data and data["cartes"]["Clairs"]["cote_attaques_pct"]
    assert r["couverture_pct"] > 90


def test_too_few_players_gives_honest_empty_report(tmp_path):
    with open(tmp_path / "trajectoires.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "t_s", "id", "joueuse", "equipe", "x_m", "y_m", "z_m"])
        for k in range(50):
            w.writerow([k, k / HZ, 1, "P1", "Clairs", 10, 10, 0.2])
            w.writerow([k, k / HZ, 2, "GD", "Foncés", 24.5, 10, 0.2])
    (tmp_path / "resume.json").write_text("{}")
    r = run_on_results(tmp_path)
    assert r["couverture_pct"] == 0 and any("Couverture limitée" in o for o in r["observations"])


# ----------------------------------------------------------------------------- calibration automatique
def test_camera_pose_recovered_from_far_rope_marks_and_vertical():
    """Caméra connue -> rayons vers les repères de la ligne d'eau (Y = 20) + verticale -> pose retrouvée."""
    from tracking3d.autocalib import _pose_from_rope
    C_true = np.array([12.0, -9.0, 4.6])
    look = np.array([12.5, 10.0, 0.0]) - C_true
    z = look / np.linalg.norm(look)
    x = np.cross(z, [0, 0, 1.0]); x /= np.linalg.norm(x)
    y = np.cross(z, x)
    M_true = np.vstack([x, y, z])                       # monde -> caméra (lignes = axes caméra)
    P = np.array([[X, 20.0, 0.0] for X in (0, 2, 2, 6, 19, 23, 23, 25)])
    rays = (P - C_true) @ M_true.T
    rays /= np.linalg.norm(rays, axis=1, keepdims=True)
    up = M_true @ np.array([0, 0, 1.0])
    M, C, err = _pose_from_rope(rays, P, up)
    assert np.linalg.norm(C - C_true) < 0.3 and err.max() < 0.2


def test_camera_track_roundtrip_and_piecewise():
    from tracking3d.autocalib import CameraTrack, PiecewiseTrack
    t = np.linspace(0, 10, 11)
    rv = np.column_stack([np.zeros(11), np.linspace(0, 0.5, 11), np.zeros(11)])
    a = CameraTrack(t, rv, np.full(11, 1500.0), np.array([12.0, -9.0, 4.6]), (1920, 1080), {"erreur_deg": 0.5})
    b = CameraTrack(t + 10, rv, np.full(11, 1600.0), np.array([12.2, -9.1, 4.7]), (1920, 1080), {"erreur_deg": 0.7})
    pw = PiecewiseTrack.from_dict(json.loads(json.dumps(PiecewiseTrack([a, b]).to_dict())))
    cam = pw.camera_at(5.0)
    assert abs(cam.K[0, 0] - 1500) < 1e-6
    assert abs(Rot.from_matrix(cam.R).as_rotvec()[1] - 0.25) < 1e-6
    assert abs(pw.camera_at(15.0).K[0, 0] - 1600) < 1e-6
    assert pw.quality["fenetres"] == 2


def test_goalkeeper_zone_and_cap_numbers():
    import numpy as np
    from tracking3d.config import PoolConfig
    from tracking3d.detect import Detection, in_goalkeeper_zone, suppress_cap_numbers
    pool = PoolConfig(length=25, width=20)
    assert in_goalkeeper_zone(np.array([1.5, 10.0, 0.1]), pool)
    assert in_goalkeeper_zone(np.array([23.0, 13.0, 0.1]), pool)
    assert not in_goalkeeper_zone(np.array([12.5, 10.0, 0.1]), pool)     # milieu de bassin
    assert not in_goalkeeper_zone(np.array([3.0, 19.8, 0.1]), pool)      # bouée de la ligne d'eau
    assert not in_goalkeeper_zone(None, pool)
    X = np.zeros(3)
    dark = [Detection("B", 100.0, 100.0, 9.0, 1.0, X)]
    number = [Detection("A", 101.0, 99.0, 3.0, 1.0, X), Detection("A", 200.0, 100.0, 8.0, 1.0, X)]
    assert len(suppress_cap_numbers(number, dark)) == 1                  # le numéro blanc disparaît
    assert len(suppress_cap_numbers(dark, number)) == 1                  # le bonnet foncé reste


def test_masks_survive_camera_facing_away():
    import numpy as np
    from tracking3d.camera import Camera
    from tracking3d.config import Config
    from tracking3d.detect import field_masks, goal_mask
    cfg = Config()
    K = np.array([[1000.0, 0, 640], [0, 1000.0, 360], [0, 0, 1]])
    for yaw in (0.0, 1.2, 3.1):           # bassin de face, en bord d'image, puis dans le dos
        c, s_ = np.cos(yaw), np.sin(yaw)
        R = np.array([[c, 0, -s_], [0, 1, 0], [s_, 0, c]]) @ np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0.0]])
        C = np.array([12.5, -9.0, 4.5])
        cam = Camera(K=K, R=R, t=-R @ C, image_size=(1280, 720))
        water, vol = field_masks(cam, cfg)
        g = goal_mask(cam, cfg)
        assert water.shape == (720, 1280) and g.shape == (720, 1280)
