"""P3-1600 : action datée par le tableau au tout début d'une 2ᵉ partie vidéo (avant la 1re lecture de cette partie) :
la raison du refus nomme la jonction des parties au lieu de « changement de période au tableau »."""
from analytics.app_bridge import merge_csv_files


def _obs(second, period, clock):
    return dict(second=second, period=period, clock_seconds=clock, ocr_confidence=0.9)


# Partie 1 : 0–90 s (Q1 lu de 1:30 à 0:02) ; partie 2 commence à 90 s (Q2 lu dès 94 s, 8:00 → …).
OBS = ([_obs(t, 1, 90 - t) for t in range(0, 89, 2)]
       + [_obs(94 + k * 2, 2, 480 - k * 2) for k in range(30)])


def test_action_before_first_reading_of_part_two_names_the_junction():
    text = "video_s,equipe,type,issue\n91,A,tir,but\n40,B,tir,arret\n120,B,tir,but\n"
    _, parsed, errors, _ = merge_csv_files([('timeline.csv', text)], scoreboard=OBS, part_offsets=[0, 90])
    assert len(parsed) == 2
    assert len(errors) == 1 and 'ligne 2' in errors[0]
    assert 'changement de période' not in errors[0]
    assert 'début de la partie 2 de la vidéo (commence à 90 s)' in errors[0]
    assert 'première lecture de cette partie à 94 s (P2 8:00)' in errors[0]
    assert 'non daté' in errors[0]


def test_single_video_keeps_the_period_change_reason():
    text = "video_s,equipe,type,issue\n91,A,tir,but\n"
    _, parsed, errors, _ = merge_csv_files([('timeline.csv', text)], scoreboard=OBS)
    assert not parsed and 'changement de période au tableau' in errors[0]


def test_reading_already_in_the_part_keeps_normal_dating():
    text = "video_s,equipe,type,issue\n97,A,tir,but\n"
    _, parsed, errors, _ = merge_csv_files([('timeline.csv', text)], scoreboard=OBS, part_offsets=[0, 90])
    assert not errors and parsed[0]['periode'] == 2
