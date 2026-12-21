"""P1-277 : penalty converti après une possession « penalty_obtenu » — pas de « une ligne manque d'un côté »."""
from analytics import events as ev
from analytics.consistency import checks

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
NAMES = {'A': 'Nice', 'B': 'Lille'}


def _msgs(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return [m for m in checks(rows, names=NAMES) if 'possession terminée' in m or 'possessions terminées' in m]


def test_penalty_goal_after_penalty_obtained_possession_is_coherent():
    body = ('1,7:00,B,,possession,but,contre_attaque,,,,,\n1,6:50,B,11,tir,but,contre_attaque,,,,,\n'
            '1,5:40,B,,possession,penalty_obtenu,jeu_place,,,,,\n1,5:38,A,2,penalty_concede,,,,,9,,\n'
            '1,5:30,B,9,tir,but,penalty,,,,,\n')
    assert not any('Lille' in m and '« but »' in m for m in _msgs(body))


def test_penalty_also_coded_as_scoring_possession_stays_coherent():
    body = ('1,5:40,B,,possession,penalty_obtenu,jeu_place,,,,,\n1,5:38,A,2,penalty_concede,,,,,9,,\n'
            '1,5:31,B,,possession,but,penalty,,,,,\n1,5:30,B,9,tir,but,penalty,,,,,\n')
    assert not any('Lille' in m and '« but »' in m for m in _msgs(body))


def test_missing_scoring_possession_still_flagged():
    # Un but de jeu placé sans possession « but » reste signalé, même avec un penalty converti couvert.
    body = ('1,7:00,B,,possession,but,jeu_place,,,,,\n1,6:50,B,11,tir,but,jeu_place,,,,,\n'
            '1,6:00,B,,possession,perte,jeu_place,,,,,\n1,5:50,B,10,tir,but,jeu_place,,,,,\n'
            '1,5:40,B,,possession,penalty_obtenu,jeu_place,,,,,\n1,5:38,A,2,penalty_concede,,,,,9,,\n'
            '1,5:30,B,9,tir,but,penalty,,,,,\n')
    assert any('Lille' in m and '3 tirs « but » mais 1 possession terminée' in m for m in _msgs(body))


def test_penalty_goal_without_penalty_possession_still_flagged():
    body = ('1,7:00,B,,possession,but,jeu_place,,,,,\n1,6:50,B,11,tir,but,jeu_place,,,,,\n'
            '1,5:30,B,9,tir,but,penalty,,,,,\n')
    assert any('Lille' in m and '2 tirs « but » mais 1 possession terminée' in m for m in _msgs(body))
