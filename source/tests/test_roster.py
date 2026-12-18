import types

import numpy as np

from tracking3d.roster import consolidate


def _scene(seed=0, fps=5, n=600):
    rng = np.random.default_rng(seed)
    t = np.arange(n) / fps
    true = [np.c_[5 + k * 3 + 2 * np.sin(t / 7 + k), 10 + 5 * np.sin(t / 11 + 2 * k)] for k in range(6)]
    players, pid = {}, 0

    def add(tr):
        nonlocal pid
        pid += 1
        players[pid] = {"team": "A", "cls": "A", "traj": tr, "pix": None, "track_ids": [pid]}

    for k in range(6):
        s = 0
        while s < n:
            e = min(n, s + int(rng.integers(20, 80)))
            tr = np.full((n, 2), np.nan)
            tr[s:e] = true[k][s:e] + rng.normal(0, .1, (e - s, 2))
            add(tr)
            s = e + int(rng.integers(0, 10))
    for k in range(3):                                   # doublons
        tr = np.full((n, 2), np.nan); tr[100:160] = true[k][100:160] + 0.3; add(tr)
    for g in range(4):                                   # fantômes (7e joueuse au même instant)
        tr = np.full((n, 2), np.nan); a = 50 + g * 100; tr[a:a + 40] = (24.0, 1.0); add(tr)
    tr = np.full((n, 2), np.nan); tr[300:340] = true[0][300:340]; tr[340:380] = true[5][340:380]; add(tr)  # piste mélangée
    return players, true, fps, n


def test_consolidate_gives_six_pure_field_players():
    players, true, fps, n = _scene()
    cfg = types.SimpleNamespace(team_a=types.SimpleNamespace(label="G", name="Granville"),
                                team_b=types.SimpleNamespace(label="C", name="CNM"))
    out, st = consolidate(players, cfg, fps, n, log=lambda *a: None)
    assert st["joueuses"] == 6
    for p in out.values():
        ok = np.isfinite(p["traj"][:, 0])
        d = np.array([np.hypot(*(p["traj"][ok] - tr[ok]).T) for tr in true])
        assert np.bincount(d.argmin(0)).max() / ok.sum() > 0.95
    occ = np.sum([np.isfinite(p["traj"][:, 0]) for p in out.values()], axis=0)
    assert occ.max() <= 6


def test_number_owned_by_one_player():
    players, true, fps, n = _scene(seed=1)
    nums = {}
    for pid, p in players.items():
        ok = np.isfinite(p["traj"][:, 0])
        if ok.sum() > 40:
            d = [np.nanmean(np.hypot(*(p["traj"][ok] - tr[ok]).T)) for tr in true]
            if min(d) < 0.5:
                nums[str(pid)] = int(np.argmin(d)) + 1
    cfg = types.SimpleNamespace(team_a=types.SimpleNamespace(label="G", name="Granville"),
                                team_b=types.SimpleNamespace(label="C", name="CNM"))
    out, _ = consolidate(players, cfg, fps, n, numbers=nums, log=lambda *a: None)
    labels = [p["label"] for p in out.values()]
    assert len(labels) == len(set(labels))


def test_goalkeeper_substitution_1_to_13():
    fps, n = 5, 400
    cfg = types.SimpleNamespace(team_a=types.SimpleNamespace(label="G", name="Granville"),
                                team_b=types.SimpleNamespace(label="C", name="CNM"))
    players = {}
    for i, (a, b, num) in enumerate([(0, 90, 1), (100, 190, None), (210, 290, 13), (300, 399, None)], start=1):
        tr = np.full((n, 2), np.nan)
        tt = np.arange(a, b) / fps
        tr[a:b] = np.c_[1.0 + 0.5 * np.sin(tt), 10.0 + 1.5 * np.sin(tt / 2)]   # la gardienne bouge
        players[i] = {"team": "A", "cls": "GK", "traj": tr, "pix": None, "track_ids": [i]}
    nums = {"1": 1, "3": 13}
    out, _ = consolidate(players, cfg, fps, n, numbers=nums, log=lambda *a: None)
    lab = {p["label"]: p["pistes"] for p in out.values()}
    assert lab == {"GG1": [1, 2], "GG13": [3, 4]}


def _witness(n, fps, stop=(250, 300)):
    """Une joueuse adverse toujours visible, immobile pendant l'arrêt de jeu (comme tout le monde)."""
    t = np.arange(n) / fps
    p = np.c_[15 + 3 * np.sin(t / 2), 8 + 2 * np.cos(t / 3)]
    p[stop[0]:stop[1]] = p[stop[0]]
    return {"team": "B", "cls": "B", "traj": p, "pix": None, "track_ids": [99]}


def test_substitution_after_stoppage_keeps_identities():
    """Une place : la n°4 joue, arrêt de jeu (tout le monde immobile), la n°9 entre. Le numéro lu une fois
    vaut pour tout le suivi de la joueuse, même avant la lecture."""
    fps, n = 5, 600
    cfg = types.SimpleNamespace(team_a=types.SimpleNamespace(label="G", name="Granville"),
                                team_b=types.SimpleNamespace(label="C", name="CNM"))
    t = np.arange(n) / fps
    path = np.c_[10 + 3 * np.sin(t / 3), 10 + 3 * np.cos(t / 4)]
    path[250:300] = path[250]                       # arrêt de jeu de 10 s : plus personne ne bouge
    players = {}
    spans = [(0, 100, None), (105, 240, 4), (310, 420, None), (425, 599, 9)]
    for i, (a, b, num) in enumerate(spans, start=1):
        tr = np.full((n, 2), np.nan); tr[a:b] = path[a:b]
        players[i] = {"team": "A", "cls": "A", "traj": tr, "pix": None, "track_ids": [i]}
    players[99] = _witness(n, fps)
    out, st = consolidate(players, cfg, fps, n, numbers={"2": 4, "4": 9}, log=lambda *a: None)
    lab = {p["label"]: p["pistes"] for p in out.values() if p["team"] == "A"}
    assert lab == {"G4": [1, 2], "G9": [3, 4]}, lab
    assert st["arrets_de_jeu"] >= 1


def test_playing_time_counts_out_of_view_but_not_stoppages():
    fps, n = 5, 600
    cfg = types.SimpleNamespace(team_a=types.SimpleNamespace(label="G", name="Granville"),
                                team_b=types.SimpleNamespace(label="C", name="CNM"))
    t = np.arange(n) / fps
    path = np.c_[10 + 3 * np.sin(t / 3), 10 + 3 * np.cos(t / 4)]
    path[250:300] = path[250]                       # arrêt de jeu de 10 s
    tr = np.full((n, 2), np.nan)
    tr[0:100] = path[0:100]; tr[180:240] = path[180:240]; tr[320:599] = path[320:599]   # hors champ entre-temps
    players = {1: {"team": "A", "cls": "A", "traj": tr, "pix": None, "track_ids": [1]}, 99: _witness(n, fps)}
    out, _ = consolidate(players, cfg, fps, n, numbers={"1": 4}, log=lambda *a: None)
    (p,) = [q for q in out.values() if q["team"] == "A"]
    jeu_s = p["jeu"].sum() / fps
    assert 100 < jeu_s < 115, jeu_s                 # 120 s moins l'arrêt (environ 10 s)


def test_substitution_during_play_is_allowed():
    """Remplacement sans arrêt de jeu (permis par le règlement) : la n°4 puis la n°9 sur la même place."""
    fps, n = 5, 600
    cfg = types.SimpleNamespace(team_a=types.SimpleNamespace(label="G", name="Granville"),
                                team_b=types.SimpleNamespace(label="C", name="CNM"))
    t = np.arange(n) / fps
    path = np.c_[10 + 3 * np.sin(t / 3), 10 + 3 * np.cos(t / 4)]
    players = {}
    for i, (a, b) in enumerate([(0, 140), (150, 290), (310, 440), (445, 599)], start=1):
        tr = np.full((n, 2), np.nan); tr[a:b] = path[a:b]
        players[i] = {"team": "A", "cls": "A", "traj": tr, "pix": None, "track_ids": [i]}
    players[99] = _witness(n, fps, stop=(0, 0))
    out, _ = consolidate(players, cfg, fps, n, numbers={"1": 4, "4": 9}, log=lambda *a: None)
    lab = {p["label"]: p["pistes"] for p in out.values() if p["team"] == "A"}
    assert set(lab) == {"G4", "G9"} and {1, 2} <= set(lab["G4"]) and 4 in lab["G9"], lab
