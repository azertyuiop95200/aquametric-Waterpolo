"""P3-2051 (sonde 645 : `sonde_youtube_capture.py --parties 2 --lille-saut --sans-but-lille --xml --feuilles juste --vitesse 1`) :
partie 1 du lien capturée jusqu'à 0:50 (1–0), partie 2 lue dès 90 s déjà à 1–1 ; le but de Lille est codé à 130 s, où le
tableau ne change plus. Le contrôle disait seulement « but, instant vidéo ou fichier vidéo à vérifier » sans citer le passage
1–0 → 1–1 lu juste avant, sans but codé près de lui, alors que le total codé est celui du tableau."""
from analytics.scoreboard_clock import coded_goals_vs_board

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, home, away):
    return {"second": float(second), "home_score": home, "away_score": away, "ocr_confidence": .9}


OBS = ([_obs(s, 0, 0) for s in range(0, 30, 4)] + [_obs(s, 1, 0) for s in range(32, 50, 4)] + [_obs(49.8, 1, 0)]
       + [_obs(s, 1, 1) for s in range(90, 181, 4)])
GRANVILLE = {"type": "tir", "issue": "but", "equipe": "A", "periode": 1, "chrono": 60, "video_s": 30}
LILLE = {"type": "tir", "issue": "but", "equipe": "B", "periode": 2, "chrono": 50, "video_s": 130}


def test_change_just_before_is_named():
    out = coded_goals_vs_board([GRANVILLE, LILLE], OBS, NAMES)
    assert len(out) == 1, out
    assert out[0].startswith("Lille but codé P2 0:50"), out
    assert ("et il est passé de 1–0 à 1–1 juste avant, entre 49,8 s et 90 s de vidéo, sans but codé à moins de 20 s, alors "
            "que le total codé est celui du tableau : sans doute ce but, marqué plus tôt — instant vidéo et chrono codés à "
            "vérifier.") in out[0], out


def test_extra_coded_goal_keeps_old_message():
    extra = dict(LILLE, video_s=150, chrono=30)  # 3 buts codés, 2 lus : rien n'est désigné
    out = coded_goals_vs_board([GRANVILLE, LILLE, extra], OBS, NAMES)
    assert out and all("juste avant" not in m for m in out), out


def test_coded_goal_near_the_change_keeps_old_message():
    near = dict(GRANVILLE, equipe="B", video_s=60)  # un but codé près du changement : il n'est pas « sans but codé »
    out = coded_goals_vs_board([dict(GRANVILLE), near, LILLE], OBS, NAMES)
    assert all("juste avant" not in m for m in out), out
