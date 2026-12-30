"""P2-2081 (sonde 648 `sonde_deux_fichiers.py --doublon video-reenc --q2-fige 20 --lille-goal-unfilmed --tableaux ecart`) :
Q1.mp4 importé deux fois (« Q1 copie.mp4 », passage filmé deux fois, lectures marquées ``refilmed_overlap``) puis Q2.mp4
ouvert à Q2 6:00 après le but de Lille du début de Q2 non filmé. Le diagnostic disait le morceau absent, mais la page
Statistiques (lectures du passage revu écartées) voyait 93 s de vidéo entre la fin de Q1 et Q2 6:00 : pas de saut, temps en
tête « sur 4:40 de jeu filmé » avec Granville en tête pendant le but de Lille. Le passage revu ne compte plus comme vidéo
filmée entre les deux lectures ; 93 s de vraie vidéo entre elles : toujours pas un saut."""
from analytics.cli import assumed_period_starts


def _obs(second, period, clock, home, away, refilmed=None):
    o = {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
         "ocr_confidence": .9, "roi_name": "top"}
    if refilmed:
        o.update(is_replay=True, replay_reason="refilmed_overlap", refilmed_window=list(refilmed))
    return o


def _match(copy_refilmed=True):
    q1 = [_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89.9, 1, 0, 1, 0)]
    win = (90.0, 180.0) if copy_refilmed else None
    copy = [_obs(s, 1, 180 - s, 1 if s >= 122 else 0, 0, win) for s in range(90, 180, 4)] + [_obs(179.8, 1, 0, 1, 0, win)]
    q2 = [_obs(s, 2, 360 - max(0, s - 183 - 20), 1, 1) for s in range(183, 270, 4)]
    return q1 + copy + q2


ROWS = [{"periode": 1}, {"periode": 2}]


def test_refilmed_copy_between_end_of_q1_and_q2_is_not_new_video():
    got = assumed_period_starts(_match(), ROWS, 480)
    assert len(got) == 1 and got[0]["period"] == 1 and got[0]["clock_after"] == 360
    assert got[0]["score_before"] == [1, 0] and got[0]["score_after"] == [1, 1]


def test_real_video_between_readings_still_no_jump():
    # même passage NON marqué revu (lectures écartées autrement) : 93 s de vidéo entre les deux lectures, pas un saut
    obs = [o for o in _match(copy_refilmed=False) if not 90 <= o["second"] < 180]
    assert assumed_period_starts(obs, ROWS, 480) == []
