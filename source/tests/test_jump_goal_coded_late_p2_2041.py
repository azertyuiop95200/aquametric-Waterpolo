"""P2-2041 (sonde 644 : `sonde_youtube_capture.py --parties 2 --lille-saut --xml`) : Q1 lue jusqu'à 0:00 (1–0), Q2 lue dès
1:30 déjà à 1–1 ; la timeline importée code le but de Lille à P2 0:50 (130 s de vidéo), où le tableau ne change pas. Le
contrôle disait du changement 1–0 → 1–1 au saut « … sinon but oublié au codage, ou instant vidéo du but codé à vérifier »
alors que le total codé (2) est celui du tableau : le but codé tard est maintenant nommé. Sinon : message inchangé."""
from analytics.scoreboard_clock import board_goals_messages


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9}


OBS = ([_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89.8, 1, 0, 1, 0)]
       + [_obs(s, 2, 90 - (s - 90), 1, 1) for s in range(90, 180, 4)])
NAMES = {"A": "Granville", "B": "Lille"}


def _goal(video, team, periode, chrono):
    return {"type": "tir", "issue": "but", "situation": "jeu_place", "equipe": team, "periode": periode,
            "chrono": chrono, "video_s": video}


def _jump_msg(msgs):
    return next(m for m in msgs if "à un saut de la vidéo" in m)


def test_goal_coded_after_the_jump_is_named():
    msg = _jump_msg(board_goals_messages([_goal(30, "A", 1, 60), _goal(130, "B", 2, 50)], OBS, NAMES))
    assert ("le but de Lille codé P2 0:50 (130 s de vidéo), où le tableau ne change pas, est le seul but codé hors d'un "
            "changement lu et le total codé est celui du tableau : sans doute ce but, codé après le saut — chrono et instant "
            "vidéo codés à vérifier.") in msg
    assert "but oublié au codage" not in msg


def test_unchanged_when_goal_missing_or_extra():
    # deux buts codés hors d'un changement lu (Lille à 60 s, avant le saut ; Granville à 170 s) : rien n'est désigné
    plain = _jump_msg(board_goals_messages([_goal(30, "A", 1, 60), _goal(60, "B", 1, 30), _goal(170, "A", 2, 10)],
                                           OBS, NAMES))
    assert "sinon but oublié au codage" in plain
    extra = _jump_msg(board_goals_messages([_goal(30, "A", 1, 60), _goal(130, "B", 2, 50), _goal(160, "B", 2, 20)],
                                           OBS, NAMES))
    assert "sinon but oublié au codage" in extra and "sans doute ce but" not in extra
