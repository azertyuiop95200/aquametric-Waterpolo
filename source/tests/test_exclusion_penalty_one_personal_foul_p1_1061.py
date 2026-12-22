"""P1-1061 : « Exclusion + penalty » (même joueuse, même instant, sans note) = UNE faute personnelle.

World Aquatics (CR 2026) art. 17.1 : une faute personnelle par faute d'exclusion ou de penalty ; le penalty accordé avec
une exclusion est la sanction du même acte (action violente 10.8.2 ; entrée irrégulière 11.1.6.2 « only one Personal
Foul »). Avant : joueuse à une faute puis « exclusion + penalty » = « 3 fautes personnelles ⛔ », sortie de l'eau à tort
(temps de jeu, +/-), exclusion définitive affichée.
"""
from analytics.app_bridge import merge_csv_files
from analytics.consistency import personal_fouls
from analytics.events import compute, fouls_by_player_period, load_events

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
LINEUP = ''.join(f'1,8:00,{T},{j},entree,,,,,,,\n' for T in 'AB' for j in range(1, 8))


def _compute(body):
    ev, errors = load_events(HEAD + LINEUP + body)
    assert not errors
    return ev, compute(ev)


def test_pair_without_note_is_one_personal_foul():
    body = ('1,6:00,A,5,exclusion,,,,,,,\n'
            '2,5:00,A,5,exclusion,,,,,,,\n2,5:00,A,5,penalty_concede,,,,,,,\n'
            '3,4:00,B,3,tir,but,,,,,,\n4,1:00,B,3,tir,arret,,,,,,\n')
    ev, S = _compute(body)
    J = S['joueuses'][('A', '5')]
    assert J['fautes_perso'] == 2
    assert J['exclusion'] == 2 and J['penalty_concede'] == 1  # chaque colonne garde sa ligne
    assert personal_fouls(ev)[('A', '5')]['definitive'] is None
    rec = fouls_by_player_period(ev)[('A', '5')]
    assert rec['total'] == 2 and rec['definitive'] is None
    # toujours dans l'eau : elle joue tout le match et subit le but de P3
    assert abs(J['minutes'] - 32) < 1e-9 and J['plus_moins'] == -1
    assert S['equipes']['A']['exclusions_commises'] == 2 and S['equipes']['A']['penalties_concedes'] == 1


def test_penalty_written_first_still_one_foul_and_third_foul_still_definitive():
    body = ('1,6:00,A,5,penalty_concede,,,,,,,\n1,6:00,A,5,exclusion,,,,,,,\n'
            '2,5:00,A,5,exclusion,,,,,,,\n'
            '3,4:00,A,5,exclusion,,,,,,,\n3,2:00,B,3,tir,but,,,,,,\n')
    ev, S = _compute(body)
    J = S['joueuses'][('A', '5')]
    assert J['fautes_perso'] == 3
    d = personal_fouls(ev)[('A', '5')]['definitive']
    assert d is not None and d['periode'] == 3
    assert J['plus_moins'] == 0  # sortie à la 3e faute (P3 04:00), avant le but adverse


def test_same_type_twice_or_other_player_not_merged():
    body = ('1,6:00,A,5,exclusion,,,,,,,\n1,6:00,A,5,exclusion,,,,,,,\n'
            '2,5:00,A,6,exclusion,,,,,,,\n2,5:00,A,7,penalty_concede,,,,,,,\n'
            '3,5:00,A,6,penalty_concede,,,,,,,\n')
    ev, S = _compute(body)
    assert S['joueuses'][('A', '5')]['fautes_perso'] == 2
    assert S['joueuses'][('A', '6')]['fautes_perso'] == 2  # instants différents : deux fautes
    assert S['joueuses'][('A', '7')]['fautes_perso'] == 1


def test_imported_exclusion_plus_penalty_counts_one_foul():
    text = ('periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,5,exclusion,\n2,6:00,A,5,Exclusion + penalty,\n')
    _, rows, errors, _ = merge_csv_files([('f.csv', text.encode())])
    assert errors == []
    assert sorted(r['type'] for r in rows) == ['exclusion', 'exclusion', 'penalty_concede']
    ev = [r for r in rows]
    from analytics.app_bridge import rows_to_csv
    events, errs = load_events(rows_to_csv(ev))
    assert not errs
    assert personal_fouls(events)[('A', '5')]['fautes'] == 2
