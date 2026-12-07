"""P1-213 : au même instant, le but avant le changement, les sorties avant les entrées (ordre des lignes indifférent)."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'
STARTERS = ''.join(f'1,8:00,A,{n},entree,,\n' for n in range(1, 8))


def _S(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return ev.compute(rows)


def test_goal_then_substitution_at_same_clock_credits_players_in_water():
    # Changement saisi AVANT le but, au même chrono (arrêt de jeu après le but).
    S = _S(STARTERS + '1,5:00,A,3,sortie,,\n1,5:00,A,9,entree,,\n1,5:00,B,7,tir,but,\n')
    assert S['joueuses'][('A', '3')]['plus_moins'] == -1   # dans l'eau au moment du but
    assert S['joueuses'][('A', '9')]['plus_moins'] == 0    # entrée après le but
    assert S['joueuses'][('A', '3')]['minutes'] == 3


def test_buzzer_goal_with_next_period_lineup_coded_first():
    # But au buzzer de P1 (0:00) et entrée d'une remplaçante au début de P2 (8:00) : même instant de jeu.
    S = _S(STARTERS + '2,8:00,A,10,entree,,\n1,0:00,A,1,sortie,,\n1,0:00,B,7,tir,but,\n')
    assert S['joueuses'][('A', '1')]['plus_moins'] == -1
    assert S['joueuses'][('A', '10')]['plus_moins'] == 0


def test_period_end_exit_and_restart_entry_keep_player_on():
    # Entrée de P2 saisie avant la sortie de fin de P1 : la joueuse reste en jeu en P2.
    S = _S(STARTERS + '2,8:00,A,2,entree,,\n1,0:00,A,2,sortie,,\n2,4:00,B,7,tir,but,\n')
    assert S['joueuses'][('A', '2')]['plus_moins'] == -1
    assert S['joueuses'][('A', '2')]['minutes'] == 16


def test_entry_coded_before_exit_is_not_eight_players_in_water():
    S = _S(STARTERS + '1,5:00,A,9,entree,,\n1,5:00,A,3,sortie,,\n')
    assert not [m for m in S['coherence'] if 'joueuses en jeu' in m], S['coherence']
    assert not [m for m in S['coherence'] if 'déjà en jeu' in m], S['coherence']


def test_action_then_exit_at_same_clock_is_not_benched():
    S = _S(STARTERS + '1,5:00,A,3,sortie,,\n1,5:00,A,3,tir,arret,\n1,5:00,A,9,entree,,\n')
    assert not [m for m in S['coherence'] if "n'est pas en jeu" in m], S['coherence']


def test_real_overcrowding_still_reported():
    S = _S(STARTERS + '1,5:00,A,9,entree,,\n')
    assert [m for m in S['coherence'] if '8 joueuses en jeu' in m]


def test_goalkeeper_swap_before_penalty_keeps_file_order():
    # Penalty tiré chrono arrêté : changement de gardienne saisi avant le tir = avant le tir (ordre du fichier gardé).
    body = STARTERS + '1,5:00,A,4,penalty_concede,,\n1,5:00,A,1,sortie,,\n1,5:00,A,13,entree,,\n1,5:00,B,7,tir,but,penalty\n'
    S = _S(body)
    assert S['joueuses'][('A', '1')]['plus_moins'] == 0
    assert S['joueuses'][('A', '13')]['plus_moins'] == -1
    S = _S(STARTERS + '1,5:00,A,4,penalty_concede,,\n1,5:00,B,7,tir,but,penalty\n1,5:00,A,1,sortie,,\n1,5:00,A,13,entree,,\n')
    assert S['joueuses'][('A', '1')]['plus_moins'] == -1
    assert S['joueuses'][('A', '13')]['plus_moins'] == 0


def test_lineup_order_keeps_other_events_in_place():
    rows, _ = ev.load_events(HEAD + '1,5:00,A,9,entree,,\n1,5:00,A,,possession,,\n1,5:00,A,3,sortie,,\n1,5:00,A,4,passe,reussie,\n')
    assert [e['type'] for e in ev.lineup_order(rows)] == ['possession', 'passe', 'sortie', 'entree']
