"""P1-278 : temps mort de l'équipe qui vient de récupérer le ballon (arrêt, perte adverse…) — pas d'alerte."""
from analytics import events as ev
from analytics.consistency import checks

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
NAMES = {'A': 'Nice', 'B': 'Lille'}
FLAG = "pour l'équipe qui n'a pas le ballon"


def _flagged(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return any(FLAG in m for m in checks(rows, names=NAMES))


def test_timeout_after_opponent_shot_saved_not_flagged():
    assert not _flagged('1,7:00,A,,possession,perte,jeu_place,,,,,\n1,6:30,B,,possession,tir_rate,contre_attaque,,,,,\n'
                        '1,6:25,B,7,tir,arret,contre_attaque,,,13,,\n1,6:15,A,,temps_mort,,,,,,,\n')


def test_timeout_after_opponent_turnover_or_own_interception_not_flagged():
    assert not _flagged('1,7:00,B,,possession,perte,jeu_place,,,,,\n1,6:50,B,7,perte,,,,,,,\n1,6:48,A,,temps_mort,,,,,,,\n')
    assert not _flagged('1,7:00,B,,possession,perte,jeu_place,,,,,\n1,6:50,A,4,interception,,,,,,,\n'
                        '1,6:48,A,,temps_mort,,,,,,,\n')


def test_timeout_after_finished_turnover_possession_not_flagged():
    # Possession adverse « fin_30s » commencée 32 s avant le temps mort : forcément terminée.
    assert not _flagged('1,7:00,B,,possession,fin_30s,jeu_place,,,,,\n1,6:28,A,,temps_mort,,,,,,,\n')


def test_timeout_during_opponent_possession_still_flagged():
    # Temps mort 10 s après le début d'une possession adverse, avant son tir : toujours signalé.
    assert _flagged('1,7:00,B,,possession,tir_rate,jeu_place,,,,,\n1,6:50,A,,temps_mort,,,,,,,\n'
                    '1,6:40,B,7,tir,arret,jeu_place,,,,,\n')
    # Possession adverse sans issue, aucun changement de ballon codé : toujours signalé.
    assert _flagged('1,7:00,B,,possession,,jeu_place,,,,,\n1,6:20,A,,temps_mort,,,,,,,\n')
    # Possession « exclusion_obtenue » : l'adversaire garde le ballon.
    assert _flagged('1,7:00,B,,possession,exclusion_obtenue,jeu_place,,,,,\n1,6:20,A,,temps_mort,,,,,,,\n')
