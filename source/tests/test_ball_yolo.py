import numpy as np

from tracking3d.ball_yolo import SPORTS_BALL, YoloBall


class _Inp:
    name = "images"
    shape = [1, 3, 640, 640]


class _FakeSess:
    """Renvoie un ballon à (300, 200) dans la fenêtre et une grosse « balle » (rejetée)."""
    def get_inputs(self):
        return [_Inp()]

    def run(self, _, feeds):
        assert feeds["images"].shape == (1, 3, 640, 640)
        out = np.zeros((1, 84, 8400), np.float32)
        out[0, :4, 0] = [300, 200, 12, 12]
        out[0, 4 + SPORTS_BALL, 0] = 0.6
        out[0, :4, 1] = [100, 100, 200, 200]
        out[0, 4 + SPORTS_BALL, 1] = 0.9
        return [out]


def test_yolo_window_coordinates_and_size_filter():
    y = YoloBall(None, session=_FakeSess())
    frame = np.zeros((1080, 1920, 3), np.uint8)
    res = y.detect(frame, (1000, 600))
    # fenêtre de 640 centrée sur (1000, 600) : coin (680, 280)
    assert len(res) == 1 and abs(res[0][0] - 980) < 1e-6 and abs(res[0][1] - 480) < 1e-6
    # fenêtre collée au bord quand le centre est près du coin
    res = y.detect(frame, (10, 10))
    assert abs(res[0][0] - 300) < 1e-6 and abs(res[0][1] - 200) < 1e-6
