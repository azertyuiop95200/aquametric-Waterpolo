"""Contrôles de cohérence du codage : signalés, jamais corrigés."""
from analytics import events as ev
from analytics.app_bridge import coding_summary
from analytics.cli import generate_report
from analytics.consistency import checks
from analytics.pool import Pool

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def _rows(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return rows


def test_action_after_third_personal_foul_is_flagged():
    rows = _rows('1,7:00,A,5,exclusion,,,,,,,\n2,6:00,A,5,penalty_concede,,,,,,,\n3,5:00,A,5,exclusion,,,,,,,\n'
                 '3,4:00,A,5,tir,but,,,,,,\n')
    msgs = checks(rows, names={'A': 'Nice', 'B': 'Lille'})
    assert any('Nice #5' in m and '3e faute personnelle' in m and 'P3 05:00' in m for m in msgs)
    S = ev.compute(rows)
    assert S['joueuses'][('A', '5')]['fautes_perso'] == 3
    assert S['coherence'] == checks(rows, Pool(), S['noms'])


def test_clean_coding_has_no_issue():
    rows = _rows('1,7:00,A,5,exclusion,,,,,,,\n1,6:40,A,5,tir,but,,3,10,,,\n1,6:00,B,7,possession,but,,,,,,\n1,5:50,B,7,tir,but,,,,,,\n')
    assert checks(rows, Pool()) == []


def test_caps_duplicate_goals_possession_mismatch_and_out_of_pool():
    rows = _rows('1,7:00,A,15,tir,but,,,,,,\n1,7:00,A,3,tir,but,,,,,,\n'
                 '1,6:00,B,2,possession,but,,,,,,\n1,5:00,B,2,possession,but,,,,,,\n1,5:10,B,2,tir,but,,40,10,,,\n')
    msgs = checks(rows, Pool.for_category('femmes'))
    assert any('Bonnet #15' in m for m in msgs)
    assert any('2 buts codés au même instant' in m for m in msgs)
    assert any('1 tir « but » mais 2 possessions' in m for m in msgs)
    assert any('hors du bassin 25×20' in m for m in msgs)


def test_report_and_summary_show_checks():
    csv = HEAD + '1,7:00,A,15,tir,but,,,,,,\n'
    html, _ = generate_report(csv, team_names=('Nice', 'Lille'))
    assert 'id="coherence"' in html and 'Bonnet #15' in html and 'F. perso' in html
    summary = coding_summary(csv, names={'A': 'Nice', 'B': 'Lille'})
    assert any('Bonnet #15 (Nice)' in m for m in summary['coherence'])


def test_goals_table_lists_scorer_assist_and_video_link():
    csv = HEAD + '1,7:00,A,5,tir,but,superiorite,,,9,125,\n1,6:00,B,3,tir,but,,,,,,\n'
    html, _ = generate_report(csv, team_names=('Nice', 'Lille'), meta={'video_link': '/matches/4#t='})
    assert 'id="listeButs"' in html and 'href="/matches/4#t=125"' in html and '#9' in html and '1–1' in html
    plain, _ = generate_report(csv, team_names=('Nice', 'Lille'))
    assert 'id="listeButs"' in plain and '#t=' not in plain


def test_mixed_numbers_and_names_for_a_team_is_flagged():
    rows = _rows('1,7:00,A,5,tir,but,,,,,,\n1,6:00,A,Martin,tir,arret,,,,,,\n1,5:00,B,4,tir,but,,,,,,\n')
    msgs = checks(rows, names={'A': 'Nice', 'B': 'Lille'})
    assert len([m for m in msgs if 'à la fois par numéro' in m]) == 1 and 'Nice' in msgs[0]


def test_goalkeeper_column_gives_saves_per_goalkeeper():
    head = HEAD.strip() + ',gardienne\n'
    rows, errors = ev.load_events(head + '1,7:00,A,5,tir,arret,,,,,,,1\n1,6:00,A,6,tir,but,,,,,,,1\n'
                                  '2,6:00,A,6,tir,arret,,,,,,,13\n2,5:00,A,6,tir,hors_cadre,,,,,,,1\n1,5:00,B,4,faute,,,,,,,,1\n')
    assert len(errors) == 1 and 'gardienne' in errors[0]
    S = ev.compute(rows)
    assert S['joueuses'][('B', '1')]['gk_cadres'] == 2 and S['joueuses'][('B', '1')]['gk_arrets'] == 1
    assert S['joueuses'][('B', '13')]['gk_arrets'] == 1
    html, _ = generate_report(head + '1,7:00,A,5,tir,arret,,,,,,,1\n', team_names=('Nice', 'Lille'))
    assert '<h3 id="gardiennes">' in html and 'Lille #1' in html
    plain, _ = generate_report(HEAD + '1,7:00,A,5,tir,arret,,,,,,\n')
    assert 'Arrêts par gardienne non mesurés' in plain


def test_penalty_shot_without_coded_penalty_foul_is_flagged():
    rows = _rows('1,7:00,B,4,penalty_concede,,,,,,,\n1,6:58,A,3,tir,but,penalty,,,,,\n2,5:00,A,3,tir,arret,penalty,,,,,\n')
    msgs = checks(rows, names={'A': 'Nice', 'B': 'Lille'})
    assert any('Nice : 2 tirs de penalty pour 1 faute de penalty adverse codée' in m for m in msgs)
    ok = _rows('1,7:00,B,4,penalty_concede,,,,,,,\n1,6:58,A,3,tir,but,penalty,,,,,\n')
    assert checks(ok) == []


def test_more_than_two_regular_time_timeouts_is_flagged_overtime_excluded():
    rows = _rows('1,5:00,A,,temps_mort,,,,,,,\n3,4:00,A,,temps_mort,,,,,,,\n5,2:00,A,,temps_mort,,,,,,,\n')
    assert checks(rows) == []  # 2 en temps réglementaire + 1 en prolongation
    rows = _rows('1,5:00,A,,temps_mort,,,,,,,\n3,4:00,A,,temps_mort,,,,,,,\n4,2:00,A,,temps_mort,,,,,,,\n')
    assert any('3 temps morts codés en temps réglementaire' in m for m in checks(rows))


def test_more_than_one_sprint_in_a_period_is_flagged():
    rows = _rows('1,0:00,A,3,sprint,,,,,,,\n2,0:00,B,4,sprint,,,,,,,\n3,0:00,A,3,sprint,,,,,,,\n4,0:00,B,4,sprint,,,,,,,\n')
    assert checks(rows) == []  # un sprint par période
    rows = _rows('1,0:00,A,3,sprint,,,,,,,\n1,3:10,B,4,sprint,,,,,,,\n')
    assert any('P1 : 2 sprints codés' in m for m in checks(rows))


def test_overtime_without_regular_time_tie_is_flagged():
    tied = _rows('1,3:00,A,3,tir,but,jeu_place,,,,,\n2,3:00,B,4,tir,but,jeu_place,,,,,\n5,1:00,A,3,tir,arret,jeu_place,,,,,\n')
    assert checks(tied) == []
    not_tied = _rows('1,3:00,A,3,tir,but,jeu_place,,,,,\n5,1:00,A,3,tir,arret,jeu_place,,,,,\n')
    assert any('en prolongation' in m and '1–0' in m for m in checks(not_tied))


def test_assist_by_the_shooter_herself_is_flagged():
    rows = _rows('1,6:40,A,5,tir,but,,,,5,,\n1,6:00,B,7,tir,but,,,,3,,\n')
    msgs = checks(rows, names={'A': 'Nice', 'B': 'Lille'})
    assert any('Nice' in m and 'même joueuse' in m and 'P1 06:40' in m for m in msgs)
    assert not any('Lille' in m and 'même joueuse' in m for m in msgs)


def test_fouls_table_lists_exclusions_with_goal_within_20s():
    csv = (HEAD + '1,7:00,B,4,exclusion,,,,,6,100,\n1,6:50,A,6,tir,but,superiorite,,,,,\n'
           '2,5:00,A,2,penalty_concede,,,,,9,,\n2,4:00,B,9,tir,but,penalty,,,,,\n')
    S = ev.compute(_rows(csv[len(HEAD):]))
    assert [(f['type'], f['but_adverse_20s']) for f in S['fautes_graves']] == [('exclusion', True), ('penalty_concede', False)]
    html, _ = generate_report(csv, team_names=('Nice', 'Lille'), meta={'video_link': '/matches/4#t='})
    block = html.split('id="listeExclusions"', 1)[1].split('</table>', 1)[0]
    assert 'Exclusion' in block and 'Penalty concédé' in block and '#6' in block and 'href="/matches/4#t=100"' in block
    assert '<td>oui</td>' in block and '<td>non</td>' in block


def test_lineup_with_more_than_seven_on_water_or_orphan_exit_is_flagged():
    body = ''.join(f'1,8:00,A,{n},entree,,,,,,,\n' for n in range(1, 8))
    rows = _rows(body + '1,7:00,B,3,sortie,,,,,,,\n')
    assert not any('Nice' in m and 'joueuses en jeu' in m for m in checks(rows, names={'A': 'Nice', 'B': 'Lille'}))
    msgs = checks(_rows(body + '1,6:00,A,8,entree,,,,,,,\n1,7:00,B,3,sortie,,,,,,,\n'), names={'A': 'Nice', 'B': 'Lille'})
    assert any('Nice : 8 joueuses en jeu à P1 06:00' in m for m in msgs)
    assert any('Lille : 1 sortie sans entrée' in m and '#3' in m for m in msgs)


def test_powerplay_shot_without_recent_opponent_exclusion_is_flagged():
    rows = _rows('1,7:00,B,4,exclusion,,,,,,,\n1,6:45,A,6,tir,but,superiorite,,,,,\n'
                 '2,5:00,A,6,tir,arret,superiorite,,,,,\n')
    msgs = checks(rows, names={'A': 'Nice', 'B': 'Lille'})
    assert any("Nice : 1 tir « en supériorité » sans exclusion" in m and 'P2 05:00' in m for m in msgs)
    only_ok = _rows('1,7:00,B,4,exclusion,,,,,,,\n1,6:45,A,6,tir,but,superiorite,,,,,\n')
    assert not any('sans exclusion adverse' in m for m in checks(only_ok))


def test_powerplay_possession_without_recent_opponent_exclusion_is_flagged():
    """P1-169 : possession 6c5 sans exclusion adverse codée dans les 20 s -> signalée (occasions surcomptées)."""
    rows = _rows('1,7:00,B,4,exclusion,,,,,,,\n1,7:00,A,,possession,but,superiorite,,,,,\n'
                 '1,6:50,A,6,tir,but,superiorite,,,,,\n2,5:00,A,,possession,tir_rate,superiorite,,,,,\n')
    msgs = checks(rows, names={'A': 'Nice', 'B': 'Lille'})
    assert any("Nice : 1 possession « en supériorité » sans exclusion" in m and 'P2 05:00' in m for m in msgs), msgs
    ok = _rows('1,7:00,B,4,exclusion,,,,,,,\n1,6:59,A,,possession,but,superiorite,,,,,\n'
               '1,6:50,A,6,tir,but,superiorite,,,,,\n')
    assert not any('en supériorité » sans exclusion adverse codée dans les 20 s précédentes ni pendant la possession' in m for m in checks(ok))
    # Sans aucune exclusion adverse codée : le contrôle 4b (occasions < buts) suffit, pas de doublon.
    none = _rows('1,7:00,A,,possession,tir_rate,superiorite,,,,,\n')
    assert not any('en supériorité » sans exclusion adverse codée dans les 20 s précédentes ni pendant la possession' in m for m in checks(none))
    # Symétrique : possession « infériorité » sans exclusion de l'équipe codée.
    inf = _rows('1,7:00,A,4,exclusion,,,,,,,\n1,6:58,A,,possession,perte,inferiorite,,,,,\n'
                '3,3:00,A,,possession,perte,inferiorite,,,,,\n')
    msgs = checks(inf, names={'A': 'Nice', 'B': 'Lille'})
    assert any("Nice : 1 possession « en infériorité » sans exclusion" in m and 'P3 03:00' in m for m in msgs), msgs


def test_action_by_player_not_on_water_is_flagged_only_when_lineups_are_coded():
    lineup = '1,8:00,A,5,entree,,,,,,,\n1,8:00,A,6,entree,,,,,,,\n'
    rows = _rows(lineup + '1,7:00,A,5,tir,but,,,,,,\n1,6:00,A,5,sortie,,,,,,,\n1,6:00,A,9,entree,,,,,,,\n'
                 '1,5:00,A,9,tir,arret,,,,,,\n1,4:00,A,5,tir,hors_cadre,,,,,,\n1,3:00,A,11,perte,,,,,,,\n')
    msgs = [m for m in checks(rows, names={'A': 'Nice', 'B': 'Lille'}) if "n'est pas en jeu" in m]
    assert len(msgs) == 1 and 'Nice : 2 actions codées pour une joueuse' in msgs[0] and 'P1 04:00' in msgs[0] and '#5' in msgs[0]
    # Sans entrées/sorties codées pour l'équipe : rien à signaler (on ne sait pas qui est en jeu).
    assert not [m for m in checks(_rows('1,7:00,A,5,tir,but,,,,,,\n')) if "n'est pas en jeu" in m]


def test_shot_after_opponent_possession_is_flagged():
    """P1-33 : tir alors que la dernière possession codée est adverse -> possession probablement non codée."""
    ok = _rows('1,8:00,A,,possession,tir_rate,,,,,,\n1,7:40,A,4,tir,arret,,,,,,\n1,7:30,B,,possession,but,,,,,,\n'
               '1,7:10,B,7,tir,but,,,,,,\n2,7:00,B,,possession,but,,,,,,\n2,6:50,A,5,penalty_concede,,,,,,,\n'
               '2,6:40,B,7,tir,but,penalty,,,,,\n')
    assert checks(ok) == []
    rows = _rows('1,8:00,B,,possession,perte,,,,,,\n1,7:50,A,3,interception,,,,,,,\n1,7:45,A,4,tir,but,,,,,,\n'
                 '2,8:00,A,,possession,but,,,,,,\n2,7:50,A,4,tir,but,,,,,,\n')
    msgs = checks(rows, names={'A': 'Nice', 'B': 'Lille'})
    assert any(m.startswith('Nice : 1 tir codé alors que la dernière possession codée est celle de l\'adversaire')
               for m in msgs), msgs


def test_team_without_any_possession_is_not_flagged():
    rows = _rows('1,8:00,B,,possession,perte,,,,,,\n1,7:45,A,4,tir,but,,,,,,\n')
    assert not any('dernière possession codée' in m for m in checks(rows))


def test_lineup_change_without_cap_is_flagged():
    # P1-36 : entrée/sortie sans bonnet acceptée à l'import mais ignorée par le temps de jeu -> signalée.
    msgs = checks(_rows('1,8:00,A,,entree,,,,,,,\n1,6:00,A,,sortie,,,,,,,\n1,5:00,B,4,entree,,,,,,,\n'),
                  names={'A': 'Nice', 'B': 'Lille'})
    assert any('Nice : 2 entrées ou sorties sans numéro de bonnet' in m and 'P1 08:00' in m for m in msgs)
    assert not any('Lille' in m and 'sans numéro' in m for m in msgs)


def test_timeout_by_team_without_ball_is_flagged():
    # P1-39 : seule l'équipe en possession peut demander un temps mort (World Aquatics).
    body = ('1,7:00,A,5,possession,,,,,,,\n1,6:30,B,,temps_mort,,,,,,,\n1,6:00,B,7,possession,perte,,,,,,\n'
            '1,5:50,B,,temps_mort,,,,,,,\n')
    msgs = checks(_rows(body), names={'A': 'Nice', 'B': 'Lille'})
    assert any('1 temps mort codé pour' in m and 'P1 06:30' in m and 'Lille' in m for m in msgs)
    # Après un but, l'une ou l'autre équipe peut demander un temps mort.
    after_goal = '1,7:00,A,5,possession,but,,,,,,\n1,6:50,A,5,tir,but,,,,,,\n1,6:40,B,,temps_mort,,,,,,,\n'
    assert not any('pour l\'équipe qui n\'a pas le ballon' in m for m in checks(_rows(after_goal)))
    # Sans possession codée : rien (on ne sait pas qui a le ballon).
    assert not any('pour l\'équipe qui n\'a pas le ballon' in m for m in checks(_rows('1,6:30,B,,temps_mort,,,,,,,\n')))


def test_penalty_located_far_from_five_metre_mark_is_flagged():
    # P1-40 : un penalty se tire à 5 m, face au but (y = 10).
    msgs = checks(_rows('1,7:00,A,5,tir,but,penalty,9,4,,,\n1,6:00,B,7,tir,but,penalty,5,10,,,\n'))
    assert any('1 penalty localisé loin' in m and 'x=9 m' in m for m in msgs)
    assert not any('loin du point des 5 m' in m for m in checks(_rows('1,6:00,B,7,tir,but,penalty,5.5,10,,,\n')))


def test_shorthanded_shot_without_own_exclusion_is_flagged():
    # P1-42 : A a des exclusions codées ; tir « en infériorité » de A 2 min après la seule exclusion -> à vérifier.
    rows = _rows('1,7:00,A,5,exclusion,,,,,,,\n1,6:50,A,3,tir,arret,inferiorite,,,,,\n1,5:00,A,4,tir,but,inferiorite,,,,,\n')
    msgs = checks(rows, names={'A': 'Nice', 'B': 'Lille'})
    hit = [m for m in msgs if 'en infériorité' in m]
    assert len(hit) == 1 and 'Nice : 1 tir « en infériorité »' in hit[0] and 'P1 05:00' in hit[0]
    # Sans aucune exclusion codée pour A : pas de signalement (non mesurable).
    rows = _rows('1,5:00,A,4,tir,but,inferiorite,,,,,\n')
    assert not any('en infériorité' in m for m in checks(rows))


def test_entry_of_player_already_on_water_is_flagged():
    # P1-43 : deux entrées sans sortie entre elles -> temps de jeu faussé, signalé (jamais corrigé d'office).
    msgs = checks(_rows('1,8:00,A,5,entree,,,,,,,\n1,6:00,A,5,entree,,,,,,,\n1,5:00,A,5,sortie,,,,,,,\n'),
                  names={'A': 'Nice', 'B': 'Lille'})
    assert any("Nice : 1 entrée d'une joueuse déjà en jeu" in m and 'P1 06:00' in m and '#5' in m for m in msgs)
    ok = checks(_rows('1,8:00,A,5,entree,,,,,,,\n1,6:00,A,5,sortie,,,,,,,\n1,5:00,A,5,entree,,,,,,,\n'),
                names={'A': 'Nice', 'B': 'Lille'})
    assert not any('déjà en jeu' in m for m in ok)


def test_possession_ending_in_exclusion_without_exclusion_line_is_flagged():
    # P1-47 : possession « exclusion_obtenue » sans ligne « exclusion » adverse -> sous-comptage signalé.
    names = {'A': 'Nice', 'B': 'Lille'}
    msgs = checks(_rows('1,7:30,A,,possession,exclusion_obtenue,,,,,,\n1,7:00,A,,possession,penalty_obtenu,,,,,,\n'), names=names)
    assert any("Nice : 1 possession terminée par « exclusion obtenue » mais 0 ligne « exclusion »" in m
               and 'Lille' in m for m in msgs)
    assert any("« penalty obtenu » mais 0 ligne « penalty concédé »" in m for m in msgs)
    ok = checks(_rows('1,7:30,A,,possession,exclusion_obtenue,,,,,,\n1,7:25,B,4,exclusion,,,,,,,\n'
                      '1,7:00,B,6,exclusion,,,,,,,\n'), names=names)
    assert not any('exclusion obtenue' in m for m in ok)


def test_period_without_any_event_between_coded_periods_is_flagged():
    # P1-49 : un fichier / une feuille de P3 oublié à l'import -> totaux partiels, signalé.
    shots = ''.join(f'{p},{m}:00,{t},4,tir,arret,,,,,,\n' for p in (1, 2, 4) for m in (6, 3) for t in 'AB')
    msgs = checks(_rows(shots))
    assert any(m.startswith('Aucun événement codé en P3 alors que P4 en a') for m in msgs)
    full = ''.join(f'{p},{m}:00,{t},4,tir,arret,,,,,,\n' for p in (1, 2, 3, 4) for m in (6, 3) for t in 'AB')
    assert not any('Aucun événement codé' in m for m in checks(_rows(full)))
    # Codage arrêté après P2 : pas de « trou », rien de signalé ici.
    half = ''.join(f'{p},{m}:00,{t},4,tir,arret,,,,,,\n' for p in (1, 2) for m in (6, 3) for t in 'AB')
    assert not any('Aucun événement codé' in m for m in checks(_rows(half)))


def test_shot_situation_contradicting_its_possession_is_flagged():
    """P2-80 : tir saisi « jeu_place » dans une possession 6c5 de la même équipe = situation à vérifier ; tir sans
    situation (hérité) et penalty jamais signalés."""
    rows = _rows('1,7:00,A,,possession,but,superiorite,,,,,\n1,6:50,A,4,tir,but,jeu_place,,,,,\n'
                 '1,6:40,B,,possession,,contre_attaque,,,,,\n1,6:35,B,7,tir,arret,,,,,,\n'
                 '1,6:30,A,,possession,,superiorite,,,,,\n1,6:25,A,9,tir,but,penalty,,,,,\n')
    msgs = [m for m in checks(rows, names={'A': 'Nice', 'B': 'Lille'}) if 'autre situation' in m]
    assert len(msgs) == 1 and msgs[0].startswith('Nice : 1 tir codé dans une autre situation') and '« Jeu placé (6c6) »' in msgs[0] and '« Supériorité (6c5) »' in msgs[0]  # P3-68 : libellés, plus les codes


def test_even_strength_shot_during_opponent_exclusion_is_flagged():
    """P1-113 : tir « jeu placé » 10 s après une exclusion adverse, rien entre les deux = supériorité probable."""
    names = {'A': 'Nice', 'B': 'Lille'}
    rows = _rows('1,7:00,B,4,exclusion,,,,,,,\n1,6:50,A,5,tir,arret,jeu_place,,,,,\n')
    assert any('Nice' in m and 'jeu placé' in m and 'supériorité probable' in m and 'P1 06:50' in m
               for m in checks(rows, names=names))
    # Le ballon est passé à l'adversaire (tir adverse) : l'exclusion a pris fin, rien n'est signalé.
    rows = _rows('1,7:00,B,4,exclusion,,,,,,,\n1,6:55,A,5,tir,arret,superiorite,,,,,\n1,6:52,B,7,tir,hors_cadre,,,,,,\n'
                 '1,6:45,A,5,tir,but,jeu_place,,,,,\n')
    assert not any('supériorité probable' in m for m in checks(rows, names=names))
    # Plus de 20 s après, ou but entre les deux : rien.
    rows = _rows('1,7:00,B,4,exclusion,,,,,,,\n1,6:30,A,5,tir,arret,jeu_place,,,,,\n')
    assert not any('supériorité probable' in m for m in checks(rows, names=names))
    rows = _rows('1,7:00,B,4,exclusion,,,,,,,\n1,6:55,A,5,tir,but,superiorite,,,,,\n1,6:50,A,6,tir,arret,jeu_place,,,,,\n')
    assert not any('supériorité probable' in m for m in checks(rows, names=names))


def test_shot_map_tooltips_use_french_issue_labels_p3_14():
    html, errors = generate_report(HEAD + '1,7:00,A,5,tir,hors_cadre,,3,10,,,\n1,6:00,A,5,tir,arret,,4,9,,,\n')
    assert not errors
    assert '#5 · hors cadre ·' in html and '#5 · arrêt ·' in html and '· hors_cadre ·' not in html


def test_low_yield_zones_are_named_as_a_general_reference_p1_171():
    body = ''.join(f'1,{7 - i}:00,A,5,tir,{"but" if i % 2 else "arret"},,{x},{y},,,\n'
                   for i, (x, y) in enumerate([(6, 2), (6, 3), (6, 17), (6, 18), (3, 10), (9, 10)]))
    html, errors = generate_report(HEAD + body)
    assert not errors
    assert 'zones à faible rendement' not in html
    assert 'des ailes à 5-8 m (zones habituellement moins rentables' in html


def test_period_length_probably_too_long_is_flagged_p2_125():
    """P2-125 : périodes de 8 min (défaut) mais aucun événement avant 7:00 restant -> durée de période à vérifier."""
    body = ''.join(f'{p},{m}:00,A,5,tir,arret,,,,,,\n' for p in (1, 2, 3) for m in (7, 6, 5, 4, 3))
    msgs = checks(_rows(body))
    assert any('Aucun événement codé au-delà de 7:00' in m and 'périodes de 7 min' in m for m in msgs), msgs
    assert not any('Aucun événement codé au-delà' in m for m in checks(_rows(body + '2,7:40,B,3,tir,but,,,,,,\n')))
    # Durée réglée à 7 min : rien à signaler.
    rows, _ = ev.load_events(HEAD + body, period_s=420)
    assert not any('Aucun événement codé au-delà' in m for m in checks(rows))
    # Codage clairsemé (moins de 3 périodes de 5 événements) : rien.
    assert not any('Aucun événement codé au-delà' in m for m in checks(_rows('1,6:00,A,5,tir,arret,,,,,,\n')))


def test_finishing_reference_is_internal_and_needs_opponent_shots_p1_172():
    pts = [(6, 2), (6, 3), (6, 17), (6, 18), (3, 10), (9, 10)]
    only_a = ''.join(f'1,{7 - i}:00,A,5,tir,{"but" if i % 2 else "arret"},,{x},{y},,,\n' for i, (x, y) in enumerate(pts))
    html, errors = generate_report(HEAD + only_a)
    assert not errors
    # Sans tirs adverses localisés, la référence = la réussite de l'équipe elle-même : pas d'écart affiché.
    assert 'Finition d' not in html and 'choixTirNonCompare' in html
    both = only_a + ''.join(f'2,{7 - i}:00,B,7,tir,{"but" if i % 3 == 0 else "hors_cadre"},,{x},{y},,,\n'
                            for i, (x, y) in enumerate(pts))
    html, errors = generate_report(HEAD + both)
    assert not errors
    assert 'Finition d' in html and 'deux équipes réunies' in html and 'choixTirNonCompare' not in html


def test_blocks_read_from_shots_explain_missing_blocker_p2_126():
    html, errors = generate_report(HEAD + '1,7:00,B,7,tir,contre,,,,,,\n1,6:00,A,5,tir,but,,,,,,\n')
    assert not errors
    assert 'contreuseNonCodee' in html and 'contreuse non codée' in html
    # Contre codé avec la contreuse : plus de note.
    html, errors = generate_report(HEAD + '1,7:00,B,7,tir,contre,,,,,,\n1,7:00,A,3,contre,,,,,,,\n1,6:00,A,5,tir,but,,,,,,\n')
    assert not errors
    assert 'contreuseNonCodee' not in html


def test_penalty_check_does_not_claim_team_penalties_are_undercounted_p1_177():
    """P1-177 : depuis P1-72 les penalties obtenus / concédés d'équipe prennent le max (fautes, tirs) : le contrôle ne
    doit plus dire « penalties obtenus sous-comptés » (le rapport affiche bien 1 à côté du penalty tiré)."""
    from analytics.cli import generate_report
    rows = _rows('1,6:58,A,3,tir,but,penalty,,,,,\n')
    msg = [m for m in checks(rows, names={'A': 'Nice', 'B': 'Lille'}) if 'de penalty pour' in m and 'adverse' in m]
    assert msg and 'obtenus » et fautes personnelles adverses sous-comptés' not in msg[0]
    assert "comptés d'après les tirs" in msg[0] and 'fautes personnelles adverses sous-comptées' in msg[0]
    html, _ = generate_report(HEAD + '1,6:58,A,3,tir,but,penalty,,,,,\n', team_names=('Nice', 'Lille'))
    import html as _h
    assert "comptés d'après les tirs" in _h.unescape(html)


def test_opponent_possession_starting_at_shot_instant_is_not_an_orphan_shot_p1_178():
    """P1-178 : tir raté de A à 7:18 et possession de B codée à 7:18 (relance) : la possession de A (7:37) précède le
    tir, aucun « tir alors que la dernière possession est celle de l'adversaire »."""
    rows = _rows('1,7:37,A,,possession,tir_rate,jeu_place,,,,,\n1,7:18,A,9,tir,arret,jeu_place,,,,,\n'
                 '1,7:18,B,,possession,perte,jeu_place,,,,,\n1,6:50,B,4,perte,,,,,,,\n')
    assert not [m for m in checks(rows) if 'dernière possession codée est celle' in m]
    # Vrai orphelin toujours signalé : possession adverse commencée AVANT le tir.
    bad = _rows('1,7:37,A,,possession,tir_rate,jeu_place,,,,,\n1,7:25,B,,possession,perte,jeu_place,,,,,\n'
                '1,7:18,A,9,tir,arret,jeu_place,,,,,\n')
    assert [m for m in checks(bad) if 'dernière possession codée est celle' in m]


def test_timeout_same_instant_as_own_possession_not_flagged_p1_178():
    rows = _rows('1,7:37,A,,possession,perte,jeu_place,,,,,\n1,7:10,B,,possession,tir_rate,jeu_place,,,,,\n'
                 '1,7:10,A,,possession,perte,jeu_place,,,,,\n1,7:10,B,,temps_mort,,,,,,,\n')
    assert not [m for m in checks(rows) if 'pour l\'équipe qui n\'a pas le ballon' in m]


def test_exclusion_during_powerplay_possession_justifies_it_p1_179():
    """P1-179 : possession commencée à 7:30, exclusion adverse à 7:15 (pendant la possession), possession codée 6c5 en
    entier : pas d'alerte. Exclusion après la possession suivante : toujours signalée."""
    rows = _rows('1,7:30,A,,possession,but,superiorite,,,,,\n1,7:15,B,4,exclusion,,,,,,,\n'
                 '1,7:05,A,6,tir,but,superiorite,,,,,\n1,6:58,B,,possession,perte,jeu_place,,,,,\n')
    assert not [m for m in checks(rows) if 'en supériorité » sans exclusion adverse codée dans les 20 s précédentes ni pendant la possession' in m]
    late = _rows('1,7:30,A,,possession,tir_rate,superiorite,,,,,\n1,7:10,B,,possession,perte,jeu_place,,,,,\n'
                 '1,6:50,B,4,exclusion,,,,,,,\n')
    msgs = [m for m in checks(late) if 'en supériorité » sans exclusion adverse codée dans les 20 s précédentes ni pendant la possession' in m]
    assert msgs and 'ni pendant la possession' in msgs[0]
    inf = _rows('1,7:30,A,,possession,perte,inferiorite,,,,,\n1,7:20,A,4,exclusion,,,,,,,\n'
                '1,7:00,B,,possession,tir_rate,superiorite,,,,,\n')
    assert not [m for m in checks(inf) if 'en infériorité » sans exclusion de l\'équipe codée dans les 20 s précédentes ni pendant la possession' in m]
