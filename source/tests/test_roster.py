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
        tr = np.full((n, 2), np.nan); tr[a:b] = (1.0, 10.0)
        players[i] = {"team": "A", "cls": "GK", "traj": tr, "pix": None, "track_ids": [i]}
    nums = {"1": 1, "3": 13}
    out, _ = consolidate(players, cfg, fps, n, numbers=nums, log=lambda *a: None)
    lab = {p["label"]: p["pistes"] for p in out.values()}
    assert lab == {"GG1": [1, 2], "GG13": [3, 4]}
