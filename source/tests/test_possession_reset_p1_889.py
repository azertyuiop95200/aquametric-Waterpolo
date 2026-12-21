"""P1-889 : une exclusion adverse remet le temps de possession à 18 s ; l'attaque peut dépasser 35-40 s sans être « non rattachée »."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
END = '1,7:00,B,,possession,tir_rate,jeu_place,,,,,\n'
SHOT = '1,7:16,A,7,tir,arret,superiorite,4,10,,,\n'   # 44 s après le début de la possession (8:00)


def _A(body):
    rows, errors = ev.load_events(HEAD + '1,8:00,A,,possession,tir_rate,jeu_place,,,,,\n' + body + SHOT + END)
    assert errors == []
    return ev.compute(rows)['equipes']['A']


def test_shot_after_opponent_exclusion_belongs_to_the_possession():
    a = _A('1,7:33,B,5,exclusion,,,,,,,\n')
    assert a['moment_tir']['tranches']['20 s et plus']['tirs'] == 1 and a['moment_tir']['non_rattaches'] == 0
    assert a['duree_possession_moy'] is None  # 60 s, 33 s après l'exclusion : une possession manque, hors moyenne


def test_without_reset_nothing_changes():
    for body in ('', '1,7:33,A,5,exclusion,,,,,,,\n'):  # rien, ou exclusion de l'équipe qui attaque
        a = _A(body)
        assert a['moment_tir']['non_rattaches'] == 1 and a['duree_possession_moy'] is None


def test_long_attack_counted_in_mean_duration():
    rows, _ = ev.load_events(HEAD + '1,8:00,A,,possession,tir_rate,jeu_place,,,,,\n1,7:35,B,5,exclusion,,,,,,,\n'
                             '1,7:15,B,,possession,tir_rate,jeu_place,,,,,\n1,6:55,A,,possession,perte,jeu_place,,,,,\n1,6:35,B,,possession,perte,jeu_place,,,,,\n')
    assert ev.compute(rows)['equipes']['A']['duree_possession_moy'] == (45 + 20) / 2


def test_exclusion_after_the_possession_could_have_ended_does_not_extend_it():
    rows, _ = ev.load_events(HEAD + '1,8:00,A,,possession,tir_rate,jeu_place,,,,,\n1,7:10,B,5,exclusion,,,,,,,\n1,7:00,A,7,tir,arret,,4,10,,,\n')
    assert ev.compute(rows)['equipes']['A']['moment_tir']['non_rattaches'] == 1
