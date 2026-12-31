"""P3-2294 (sonde 669 `sonde_deux_fichiers.py --duree 8:00 --doublon video-reenc-avant --sans-chrono --dater
--lille-goal-unfilmed --code-lille 6:10 --feuilles ecart --tableaux juste`) : « 0 Q1 copie.mp4 » puis « Q1.mp4 » (même partie
importée deux fois) puis Q2 ; but lu au tableau au saut P1 0:00 → P2 5:57 : « P1 0:00 puis P2 5:57 en 93,1 s de vidéo : début
de P2 non filmé si les périodes durent plus de 7:30 » comptait les 90 s de Q1 revue comme du jeu de P2."""
from analytics.scoreboard_clock import video_jump_between


def _o(second, period, clock, **kw):
    return dict({"second": float(second), "period": period, "clock_seconds": clock, "home_score": 1, "away_score": 0,
                 "ocr_confidence": .9}, **kw)


REPLAY = {"is_replay": True, "replay_reason": "refilmed_overlap", "refilmed_window": [90.0, 180.0]}
OBS = ([_o(s, 1, 90 - s) for s in range(0, 90, 10)] + [_o(89.9, 1, 0)]
       + [_o(s, 1, int(90 - (s - 90)), **REPLAY) for s in range(90, 180, 10)]
       + [_o(183.0, 2, 357), _o(190.0, 2, 350)])


def test_refilmed_passage_is_not_video_where_p2_could_have_been_played():
    txt = video_jump_between(OBS, 89.9, 183.0)
    assert txt == ("P1 0:00 puis P2 5:57 en 3,1 s de vidéo nouvelle (hors 90 s de passage revu, filmé deux fois) : début "
                   "de P2 non filmé si les périodes durent plus de 6:00")


def test_without_refilmed_passage_unchanged():
    plain = [dict(o) for o in OBS if not o.get("is_replay")]
    assert video_jump_between(plain, 89.9, 183.0) == (
        "P1 0:00 puis P2 5:57 en 93,1 s de vidéo : début de P2 non filmé si les périodes durent plus de 7:30")
