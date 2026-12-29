"""P2-1950 (sonde du passage 635 : `sonde_youtube_capture.py --recapture courte-avant --vitesse 1 --xml --xml-decalage 30`) :
timeline décalée de 30 s, deux buts codés : chaque but était dit à part (« instant vidéo du but à vérifier », « instant
vidéo ou chrono codé à vérifier ») sans dire que les deux instants sont décalés du même bloc (l'écart constant P1-64 exige
3 événements). Désormais : un seul message quand le chrono codé de chaque but est lu sur un changement de score différent,
au même décalage."""
from analytics.scoreboard_clock import coding_vs_board, usable_readings

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, clock, left, right):
    return {"second": float(second), "period": 1, "clock_seconds": float(clock), "home_score": left, "away_score": right,
            "ocr_confidence": 0.9}


# Q1 1:30 → 0:00 de 0 à 90 s ; but de Granville vers 30 s, de Lille vers 60 s
OBS = [_obs(t, 90 - t, 1 if t >= 31 else 0, 1 if t >= 60 else 0) for t in range(0, 91, 3)]


def _goal(team, video, clock):
    return {"type": "tir", "issue": "but", "equipe": team, "periode": 1, "chrono": clock, "video_s": video}


def test_deux_buts_decales_du_meme_bloc_un_seul_message():
    msgs = coding_vs_board([_goal("A", 0, 60), _goal("B", 30, 30)], usable_readings(OBS), NAMES, observations=OBS)
    assert len(msgs) == 1, msgs
    m = msgs[0]
    assert m.startswith("Les 2 buts codés contrôlés sont tous en écart avec le tableau lu par la vidéo (instants vidéo de "
                        "0 s à 30 s), et le chrono codé de chacun est lu au tableau sur un changement de score, environ "), m
    assert "s plus loin dans la vidéo — instants vidéo du codage décalés d'un bloc" in m, m


def test_decalages_differents_messages_separes():
    # Lille décalée de 30 s, Granville codée à 25 s (5 s avant son but : concorde) → un seul but en écart, message à part
    msgs = coding_vs_board([_goal("A", 28, 60), _goal("B", 30, 30)], usable_readings(OBS), NAMES, observations=OBS)
    assert len(msgs) == 1 and msgs[0].startswith("Lille but codé P1 0:30"), msgs


def test_meme_changement_pour_les_deux_buts_pas_de_bloc():
    # deux buts codés avec le même chrono (celui du but de Lille) : pas un décalage d'un bloc
    msgs = coding_vs_board([_goal("A", 0, 30), _goal("B", 3, 30)], usable_readings(OBS), NAMES, observations=OBS)
    assert not any("décalés d'un bloc" in m for m in msgs), msgs


# P3-1951 (sonde 635 `--parties 2 --xml --xml-decalage 30 --recapture courte-apres --recapture-partie 2`) : le chrono codé du
# but de Lille (P2 0:50) n'est pas encore capturé ; son écart de chrono (30 s) est celui du décalage du but de Granville.
OBS2 = OBS + [{"second": float(100 + t), "period": 2, "clock_seconds": float(90 - t), "home_score": 1, "away_score": 1,
               "ocr_confidence": 0.9} for t in range(0, 29, 3)]


def _goal2(team, video, period, clock):
    return {"type": "tir", "issue": "but", "equipe": team, "periode": period, "chrono": clock, "video_s": video}


def test_but_non_situe_au_meme_ecart_admis():
    goals = [_goal("A", 0, 60), _goal2("B", 103, 2, 57)]  # board lu à 103 s : P2 1:27 ; codé 0:57 → écart 30 s
    msgs = coding_vs_board(goals, usable_readings(OBS2), NAMES, observations=OBS2)
    assert len(msgs) == 1, msgs
    m = msgs[0]
    assert ": le chrono codé de l'un d'eux est lu au tableau sur un changement de score, environ " in m, m
    assert "et l'écart de chrono de l'autre (Lille P2 0:57, chrono codé pas lu au tableau : pas encore capturé ou non filmé) " \
           "est le même — instants vidéo du codage décalés d'un bloc" in m, m


def test_but_non_situe_a_un_autre_ecart_messages_separes():
    goals = [_goal("A", 0, 60), _goal2("B", 103, 2, 40)]  # écart 47 s, pas 30
    msgs = coding_vs_board(goals, usable_readings(OBS2), NAMES, observations=OBS2)
    assert not any("décalés d'un bloc" in m for m in msgs), msgs
