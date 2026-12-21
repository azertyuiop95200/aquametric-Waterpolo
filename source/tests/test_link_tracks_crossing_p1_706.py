"""P1-706 : deux coéquipières qui se croisent à ~0,6 m ne doivent plus échanger leurs pistes anonymes (la liaison
gloutonne au plus proche de la dernière position, sans direction de nage, les échangeait -> saut latéral compté dans
la vitesse max)."""
import random

from analytics.pipeline import link_tracks, _predicted


def _crossing(seed, step=0.5, lateral=0.6, speed=0.8, noise=0.10):
    rng = random.Random(seed)
    frames, truth = [], []
    t = 0.0
    while t <= 12.0 + 1e-9:
        a = (5.0 + speed * t, 10.0)               # nage vers la droite
        b = (15.0 - speed * t, 10.0 + lateral)    # nage vers la gauche, 0,6 m à côté
        ps = [(0, a), (1, b)]
        rng.shuffle(ps)
        frames.append(dict(t=round(t, 6), players=[
            dict(team='A', x=x + rng.gauss(0, noise), y=y + rng.gauss(0, noise)) for _, (x, y) in ps]))
        truth.append([i for i, _ in ps])
        t += step
    return frames, truth


def _switches(frames, truth, tracks):
    label = {}
    for f, ids in zip(frames, truth):
        for p, i in zip(f['players'], ids):
            label[(f['t'], p['x'], p['y'])] = i
    n = 0
    for tr in tracks.values():
        seq = [label[pt] for pt in tr['points']]
        n += sum(1 for u, v in zip(seq, seq[1:]) if u != v)
    return n


def test_crossing_swimmers_keep_their_tracks():
    total = 0
    for seed in range(40):
        frames, truth = _crossing(seed)
        tracks = link_tracks(frames, step_s=0.5)
        assert len(tracks) == 2                    # aucune piste coupée
        total += _switches(frames, truth, tracks)
    assert total <= 2, total                       # ancienne liaison : 8 échanges sur 40 croisements


def test_prediction_follows_swimming_direction_and_is_capped():
    pts = [(0.0, 0.0, 0.0), (0.5, 0.4, 0.0), (1.0, 0.8, 0.0)]
    x, y = _predicted(pts, 1.5)
    assert abs(x - (0.8 + 0.7 * 0.8 * 0.5)) < 1e-9 and y == 0.0
    assert _predicted([(0.0, 3.0, 4.0)], 0.5) == (3.0, 4.0)        # un seul point : pas de vitesse inventée
    x, _ = _predicted([(0.0, 0.0, 0.0), (1.0, 10.0, 0.0)], 2.0)    # 10 m/s = bruit / saut : plafonné à 2 m/s
    assert abs(x - (10.0 + 0.7 * 2.0)) < 1e-9


def test_isolated_players_unchanged():
    frames = [dict(t=k * 0.5, players=[dict(team='A', x=2 + 0.4 * k, y=5.0), dict(team='B', x=20 - 0.4 * k, y=15.0)])
              for k in range(10)]
    tracks = link_tracks(frames)
    assert sorted(len(t['points']) for t in tracks.values()) == [10, 10]
