"""P2-2541 (suite de P2-2530 / P2-2540) : match YouTube capturé lien par lien (lectures ``partie``) : les contrôles du
codage avec le tableau (équipe du but, buts codés, chrono codé) disaient « but codé à 30 s de vidéo » — instant de la
chronologie du match, pas d'une vidéo. Vidéo importée / lien unique : inchangé (tests P2-1387, P2-1385)."""
from analytics.scoreboard_clock import _in_match_chronology, coded_goal_team_mismatch, coding_vs_board, usable_readings

from tests.test_coded_goal_vs_board_p2_1385 import NAMES, OBS, _goal


def _parts(obs):
    return [dict(o, partie=1 if float(o["second"]) < 45 else 2) for o in obs]


def test_team_check_in_match_chronology():
    msgs = coded_goal_team_mismatch([_goal(30, "B"), _goal(62, "B")], _parts(OBS), "left", NAMES)
    assert msgs == ["Lille but codé à 30 s de la chronologie du match ; au même moment le tableau montre un but de "
                    "Granville (2–1 → 3–1 entre 30 s et 36 s) — équipe du but à vérifier."]
    assert "30 s de vidéo" in coded_goal_team_mismatch([_goal(30, "B"), _goal(62, "B")], OBS, "left", NAMES)[0]


def test_clock_check_in_match_chronology():
    obs = _parts(OBS)
    goal = dict(_goal(62, "B"), periode=1, chrono=300)
    msgs = coding_vs_board([goal], usable_readings(obs), NAMES, observations=obs)
    assert msgs and "s de la chronologie du match indique" in msgs[0] and "s de vidéo" not in msgs[0], msgs


def test_helper_keeps_single_video_and_replay_duration():
    two = [{"second": 1, "partie": 1}, {"second": 200, "partie": 2}]
    assert _in_match_chronology(["à 12 s de vidéo"], [{"second": 1}]) == ["à 12 s de vidéo"]
    assert _in_match_chronology(["en 5 s de vidéo nouvelle"], two) == ["en 5 s de vidéo nouvelle"]
    assert _in_match_chronology(["à 12,5 s de vidéo"], two) == ["à 12,5 s de la chronologie du match"]
