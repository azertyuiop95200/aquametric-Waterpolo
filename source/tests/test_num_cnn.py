import numpy as np

from tracking3d import num_cnn


class _Fixed(num_cnn.Reader):
    """Lecteur factice : réponses imposées (pour tester le vote seul)."""

    def __init__(self, answers, classes, C):
        super().__init__({k: np.zeros(1) for k in ("W1", "b1", "W2", "b2", "W3", "b3", "W4", "b4")}, classes, C)
        self._a = np.array(answers)

    def answers(self, crops):
        return self._a[:len(crops)], None


def _conf(classes, bias=None):
    K = len(classes)
    C = np.full((K, K), 0.02)
    for i in range(K):
        C[i, i] = 0.5
    x = classes.index("x")
    C[:, x] += 0.4
    C[x] = 0.01
    C[x, x] = 0.85
    if bias is not None:                      # le lecteur répond souvent « bias » sur une vignette illisible
        C[x, classes.index(bias)] = 0.12
    return C / C.sum(1, keepdims=True)


def test_vote_ignores_frequent_false_reading():
    cl = [str(i) for i in range(1, 15)] + ["x"]
    x, three, seven = cl.index("x"), cl.index("3"), cl.index("7")
    # 20 vignettes illisibles dont 3 lues « 3 » à tort (biais connu), 4 vraies lectures « 7 »
    ans = [x] * 13 + [three] * 3 + [seven] * 4
    r = _Fixed(ans, cl, _conf(cl, bias="3"))
    num, marg, _ = r.vote([None] * len(ans))
    assert num == 7 and marg >= 2.0


def test_vote_uncertain_without_evidence():
    cl = [str(i) for i in range(1, 15)] + ["x"]
    r = _Fixed([cl.index("x")] * 10, cl, _conf(cl))
    assert r.vote([None] * 10)[0] is None


def test_vote_respects_allowed_numbers():
    cl = [str(i) for i in range(1, 15)] + ["x"]
    ans = [cl.index("13")] * 3 + [cl.index("x")] * 5
    r = _Fixed(ans, cl, _conf(cl))
    assert r.vote([None] * len(ans), allowed=(1, 13))[0] == 13


def test_best_shots_keeps_biggest_sharp_caps():
    rng = np.random.default_rng(0)
    frame = rng.integers(0, 255, (400, 600, 3)).astype(np.uint8)
    bs = num_cnn.BestShots(k=3, rmin=10, gap=1)
    for k, r in enumerate([12, 30, 15, 25, 11, 40]):
        bs.offer(7, k, frame, 300, 200, r)
    assert len(bs.crops(7)) == 3
    assert bs.frames(7) == [1, 3, 5]
    bs.offer(8, 0, frame, 5, 5, 20)            # bonnet au bord de l'image : pas de vignette
    assert bs.crops(8) == []


def test_same_team_same_time_cannot_share_number():
    a = {"cls": "B", "frames": {1, 2, 3}, "num": 10, "marg": 9.0, "ranking": [(10, -1.0), (8, -9.0)]}
    b = {"cls": "B", "frames": {2, 3, 4}, "num": 10, "marg": 4.0, "ranking": [(10, -2.0), (8, -6.0), (2, -12.0)]}
    c = {"cls": "A", "frames": {2}, "num": 10, "marg": 5.0, "ranking": [(10, -1.0), (3, -8.0)]}
    d = {"cls": "B", "frames": {50, 51}, "num": 10, "marg": 3.0, "ranking": [(10, -1.0), (2, -7.0)]}
    out = num_cnn.resolve_conflicts({"a": a, "b": b, "c": c, "d": d})
    assert out == {"a": 10, "b": 8, "c": 10, "d": 10}
