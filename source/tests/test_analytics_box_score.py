"""Feuille de match en totaux par joueuse : importée telle quelle, jamais datée, comparée au codage."""
import re

from analytics import box_score
from analytics import events as ev
from analytics.app_bridge import team_aliases

SHEET = """Team;Cap;Name;Goals;Shots;EF;Saves
Nice;1;Durand;0;0;0;9
Nice;5;Martin;3;6;2;
Lille;#4;Petit;2;5;1;
TOTAL;;;5;11;3;9
"""


def test_detects_box_score_versus_event_log():
    assert box_score.is_box_score(SHEET)
    assert not box_score.is_box_score('periode,chrono,equipe,joueur,type,issue\n')
    assert not box_score.is_box_score('equipe,joueur,nom\n')


def test_parse_maps_vocabulary_team_names_and_skips_total():
    rows, errors = box_score.parse_files([('feuille.csv', SHEET)], team_aliases('Nice', 'Lille'))
    assert not errors, errors
    assert len(rows) == 3
    martin = next(r for r in rows if r['joueur'] == '5')
    assert martin == {'equipe': 'A', 'joueur': '5', 'nom': 'Martin', 'buts': 3, 'tirs': 6, 'exclusions': 2}
    assert next(r for r in rows if r['joueur'] == '4')['equipe'] == 'B'
    tot = box_score.team_totals(rows)
    assert tot['A'] == {'buts': 3, 'tirs': 6, 'exclusions': 2, 'arrets': 9}
    assert 'arrets' not in tot['B']  # absent ≠ zéro
    assert box_score.from_csv(box_score.to_csv(rows)) == rows


def test_invalid_rows_rejected_not_guessed():
    text = 'equipe,joueur,buts,tirs\nA,3,4,2\nA,5,-1,\nC,6,1,1\nA,7,x,\nA,8,1,2\nA,8,1,2\n'
    rows, errors = box_score.parse_files([('f.csv', text)])
    assert [r['joueur'] for r in rows] == ['8']
    assert len(errors) == 5 and any('buts ≤ tirs' in e for e in errors) and any('déjà présente' in e for e in errors)


def test_comparison_with_coding_and_html():
    rows, _ = box_score.parse_files([('feuille.csv', SHEET)], team_aliases('Nice', 'Lille'))
    coded, _ = ev.load_events('periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,6:00,A,5,tir,but\n'
                              '1,5:00,A,5,tir,but\n1,4:00,B,4,tir,but\n1,3:00,A,5,exclusion,\n')
    names = {'A': 'Nice', 'B': 'Lille'}
    msgs = box_score.compare_with_coding(rows, coded, names)
    assert 'Lille : 2 buts sur la feuille importée, 1 dans le codage.' in msgs
    assert any('Nice #5 : 2 exclusions sur la feuille, 1' in m for m in msgs)
    assert not any('Nice #5 : 3 buts' in m for m in msgs)
    html = box_score.render_html(rows, names, msgs)
    assert 'id="feuilleTotaux"' in html and 'Total Nice' in html and 'Durand' in html and 'Écarts avec le codage' in html


def test_missing_goals_column_is_not_compared_as_zero_and_shots_are_compared():
    rows, errors = box_score.parse_files([('f.csv', 'equipe,joueur,exclusions\nA,5,1\n')])
    assert not errors, errors
    coded, _ = ev.load_events('periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,3:00,A,5,exclusion,\n')
    assert box_score.compare_with_coding(rows, coded) == []  # pas de « 0 but sur la feuille » inventé
    rows, _ = box_score.parse_files([('f.csv', 'equipe,joueur,buts,tirs\nA,5,1,4\n')])
    msgs = box_score.compare_with_coding(rows, coded, {'A': 'Nice', 'B': 'Lille'})
    assert msgs == ['Nice #5 : 4 tirs sur la feuille, 1 dans le codage.',
                    # P2-1216 : aucun tir manqué codé dans le match -> la raison probable de l'écart de tirs est dite
                    "Tirs : seuls des buts sont codés (Nice) — tirs manqués non codés, d'où probablement les écarts de tirs ci-dessus."]


def test_box_score_cap_column_wins_over_player_name():
    """P1-54 : « Player » + « Cap » : le bonnet identifie la joueuse, « Player » devient le nom."""
    from analytics import box_score as bs
    for text in ("Team,Player,Cap,Goals,Shots\nA,Martin,5,2,4\n", "Team,Cap,Player,Goals,Shots\nA,5,Martin,2,4\n"):
        rows, errors = bs.parse_files([("t.csv", text)], {})
        assert not errors and rows[0]['joueur'] == '5' and rows[0]['nom'] == 'Martin'
    rows, _ = bs.parse_files([("t.csv", "Team,Cap,Player,Name,Goals\nA,5,Martin,Léa Martin,2\n")], {})
    assert rows[0]['nom'] == 'Léa Martin'


def test_comparison_extends_to_assists_saves_drawn_and_penalties_only_when_coded():
    """P2-58 : passes décisives, arrêts, exclusions provoquées, penalties concédés comparés seulement si le codage
    attribue cette statistique dans l'équipe — jamais « 0 dans le codage » pour une statistique non codée."""
    sheet = ('equipe,joueur,buts,passes_dec,arrets,excl_provoquees,penalties_concedes\n'
             'A,1,0,,5,,\nA,5,1,2,,1,1\nB,1,0,,3,,\nB,4,1,1,,2,0\n')
    rows, errors = box_score.parse_files([('f.csv', sheet)])
    assert not errors, errors
    coded, errs = ev.load_events(
        'periode,chrono,equipe,joueur,type,issue,joueur2,gardienne\n'
        '1,7:00,A,5,tir,but,8,1\n'        # but de A#5, passe A#8, gardienne B#1
        '1,6:00,A,5,tir,arret,,1\n'       # arrêt B#1
        '1,5:00,B,4,tir,but,,\n'          # aucune passeuse ni gardienne codée côté B
        '1,4:00,B,3,exclusion,,5\n'       # exclusion provoquée par A#5
        '1,3:00,A,5,penalty_concede,,\n')
    assert not errs, errs
    msgs = box_score.compare_with_coding(rows, coded, {'A': 'Nice', 'B': 'Lille'})
    assert 'Nice #5 : 2 passes déc. sur la feuille, 0 dans le codage.' in msgs
    assert 'Lille #1 : 3 arrêts sur la feuille, 1 dans le codage.' in msgs
    # Non codés : passes décisives de B, arrêts de A (aucun tir de B avec gardienne), provocations de B.
    assert not any(m.startswith('Lille #4 : 1 passes') for m in msgs)
    assert not any(m.startswith('Nice #1') for m in msgs)
    assert not any('Lille #4 : 2 excl' in m for m in msgs)
    # Exclusion provoquée par A#5 et penalty concédé par A#5 : concordants.
    assert not any('Nice #5 : 1 excl. prov.' in m or 'pen. concédés' in m for m in msgs)


def test_player_gap_mentions_team_events_coded_without_player():
    """P1-59 : but codé sans tireuse → l'écart par joueuse le dit (l'action n'est pas absente du codage)."""
    rows, _ = box_score.parse_files([('f.csv', 'equipe,joueur,buts,exclusions\nA,5,2,1\n')])
    coded, _ = ev.load_events('periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,6:00,A,,tir,but\n'
                              '1,5:00,A,,exclusion,\n')
    msgs = box_score.compare_with_coding(rows, coded, {'A': 'Nice', 'B': 'Lille'})
    assert "Nice #5 : 2 buts sur la feuille, 1 dans le codage (1 but de l'équipe codé sans joueuse)." in msgs
    assert "Nice #5 : 1 exclusion sur la feuille, 0 dans le codage (1 exclusion de l'équipe codée sans joueuse)." in msgs
    assert not any(m.startswith('Nice :') for m in msgs)  # total d'équipe concordant (2 buts)


def test_team_totals_for_shots_and_exclusions_only_when_column_complete():
    """P2-59 : total d'équipe tirs / exclusions comparé (actions sans joueuse comprises) si la colonne est complète."""
    coded, _ = ev.load_events('periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,6:00,A,,tir,arret\n'
                              '1,5:00,A,,exclusion,\n')
    rows, _ = box_score.parse_files([('f.csv', 'equipe,joueur,buts,tirs,exclusions\nA,5,1,3,0\nA,7,0,0,0\n')])
    msgs = box_score.compare_with_coding(rows, coded, {'A': 'Nice', 'B': 'Lille'})
    assert 'Nice : 3 tirs sur la feuille importée, 2 dans le codage.' in msgs
    assert 'Nice : 0 exclusion sur la feuille importée, 1 dans le codage.' in msgs
    rows, _ = box_score.parse_files([('f.csv', 'equipe,joueur,buts,tirs\nA,5,1,3\nA,7,0,\n')])
    msgs = box_score.compare_with_coding(rows, coded, {'A': 'Nice', 'B': 'Lille'})
    assert not any(m.startswith('Nice : 3 tir') for m in msgs)  # colonne tirs incomplète : pas de total


def test_box_score_goals_checked_against_scoreboard_reading():
    """P1-61 : buts d'une feuille de totaux comparés au dernier score relu au tableau (mêmes règles que le score codé)."""
    from analytics.app_bridge import score_check
    ok = score_check({"A": 9, "B": 7}, {"left": 7, "right": 9, "second": 1900.0}, source="feuille")
    assert ok["status"] == "concordant" and "total de la feuille importée" in ok["message"]
    bad = score_check({"A": 9, "B": 7}, {"left": 10, "right": 7}, source="feuille")
    assert bad["status"] == "ecart" and "dans la feuille de totaux" in bad["message"] and "codage" not in bad["message"]
    low = score_check({"A": 9, "B": 7}, {"left": 5, "right": 4}, source="feuille")
    assert low["status"] == "partiel"
    assert score_check({"A": 9, "B": 7}, None, source="feuille") is None
    # Score codé : messages inchangés.
    assert "score codé (9–7)" in score_check({"A": 9, "B": 7}, {"left": 10, "right": 7})["message"]


def test_drawn_penalty_compared_separately_when_sheet_has_the_column():
    """P1-78 : feuille officielle avec « exclusions provoquées » ET « penalties obtenus » séparés : un penalty provoqué
    codé ne crée plus un faux écart d'exclusions provoquées. Sans la colonne, regroupement historique conservé."""
    coded, errs = ev.load_events('periode,chrono,equipe,joueur,type,issue,joueur2\n'
                                 '1,4:00,B,3,exclusion,,5\n1,3:00,B,2,penalty_concede,,5\n')
    assert not errs, errs
    sep, errors = box_score.parse_files([('f.csv', 'equipe,joueur,buts,excl_provoquees,penalties_obtenus\nA,5,0,1,1\n')])
    assert not errors, errors
    assert not any('Équipe A #5' in m for m in box_score.compare_with_coding(sep, coded))
    sep_bad, _ = box_score.parse_files([('f.csv', 'equipe,joueur,buts,excl_provoquees,penalties_obtenus\nA,5,0,1,0\n')])
    assert 'Équipe A #5 : 0 pen. obtenus sur la feuille, 1 dans le codage.' in box_score.compare_with_coding(sep_bad, coded)
    grouped, _ = box_score.parse_files([('f.csv', 'equipe,joueur,buts,excl_provoquees\nA,5,0,2\n')])
    assert not any('Équipe A #5' in m for m in box_score.compare_with_coding(grouped, coded))


def test_combined_goals_shots_column_is_split_not_guessed():
    """P2-68 : colonne « G/Sh » avec des cellules « 2/5 » : feuille reconnue, buts et tirs séparés ; illisible = rejet."""
    text = "Team;Cap;Name;G/Sh;EF\nNice;5;Martin;3/6;2\nNice;7;Roux;-;0\nLille;4;Petit;2 - 5;1\nLille;9;Bon;4;0\nLille;10;Vert;5/2;0\n"
    assert box_score.is_box_score(text)
    rows, errors = box_score.parse_files([('f.csv', text)], team_aliases('Nice', 'Lille'))
    by_cap = {r['joueur']: r for r in rows}
    assert by_cap['5']['buts'] == 3 and by_cap['5']['tirs'] == 6
    assert 'buts' not in by_cap['7'] and 'tirs' not in by_cap['7']  # « - » = non renseigné, jamais 0/0
    assert (by_cap['4']['buts'], by_cap['4']['tirs']) == (2, 5)
    assert '9' not in by_cap and '10' not in by_cap
    assert len(errors) == 2 and any('illisible' in e for e in errors) and any('buts ≤ tirs' in e for e in errors)
    assert box_score.is_box_score("equipe,joueur,Buts / Tirs\nA,4,1/2\n")


def test_separate_goals_and_shots_columns_win_over_combined_one():
    text = "equipe,joueur,buts,tirs,goals/shots\nA,4,1,3,9/9\n"
    rows, errors = box_score.parse_files([('f.csv', text)])
    assert not errors and (rows[0]['buts'], rows[0]['tirs']) == (1, 3)


def test_playing_time_written_min_sec_is_read_not_rejected():
    """P2-69 : temps de jeu « 24:35 » (feuilles officielles) faisait rejeter toute la ligne de la joueuse."""
    text = "equipe,joueur,buts,min\nA,4,1,24:35\nA,5,0,12.5\nA,6,0,7:75\n"
    rows, errors = box_score.parse_files([('f.csv', text)])
    assert {r['joueur']: r['minutes'] for r in rows} == {'4': 24.58, '5': 12.5}
    assert len(errors) == 1 and 'min:s' in errors[0]


OFFICIAL_TWO_BLOCKS = """Feuille de match;;;
Championnat N1 - journée 4;;;
Granville;;;
Bonnet;Nom;Buts;Tirs
5;Martin;2;4
Total;;2;4

Nice;;;
Bonnet;Nom;Buts;Tirs
3;Dupont;1;3
"""


def test_sheet_without_team_column_reads_team_from_block_titles():
    """P2-81 : feuille officielle en un bloc par équipe, sans colonne equipe."""
    rows, errors = box_score.parse_files([('feuille.csv', OFFICIAL_TWO_BLOCKS)], team_aliases('Granville', 'Nice'))
    assert errors == []
    assert [(r['equipe'], r['joueur'], r['buts']) for r in rows] == [('A', '5', 2), ('B', '3', 1)]


def test_sheet_without_team_column_reads_team_from_file_name():
    sheet = "Bonnet;Buts;Tirs\n5;2;4\n"
    rows, errors = box_score.parse_files([('B.csv', sheet), ('Equipe_A.csv', sheet)], {})
    assert errors == [] and [(r['equipe'], r['joueur']) for r in rows] == [('B', '5'), ('A', '5')]
    rows, errors = box_score.parse_files([('granville.csv', sheet)], team_aliases('Granville', 'Nice'))
    assert [r['equipe'] for r in rows] == ['A']


def test_sheet_without_team_column_is_never_guessed():
    sheet = "Bonnet;Buts;Tirs\n5;2;4\n"
    rows, errors = box_score.parse_files([('stats.csv', sheet)], team_aliases('Granville', 'Nice'))
    assert rows == [] and 'colonne equipe absente' in errors[0]
    # Titres qui ne nomment pas exactement une équipe saisie : refus, rien n'est attribué.
    rows, errors = box_score.parse_files([('feuille.csv', OFFICIAL_TWO_BLOCKS)], {})
    assert rows == [] and errors
    # Bloc avant tout titre reconnu : lignes refusées, bloc titré suivant lu.
    text = "Bonnet;Buts\n5;1\nNice;\nBonnet;Buts\n3;2\n"
    rows, errors = box_score.parse_files([('stats.csv', text)], team_aliases('Granville', 'Nice'))
    assert [(r['equipe'], r['joueur']) for r in rows] == [('B', '3')]
    assert any('équipe inconnue' in e for e in errors)


def test_same_player_in_two_files_merges_complementary_columns():
    """P2-82 : buts dans un fichier, exclusions dans un autre -> une seule ligne par joueuse, rien d'additionné."""
    goals = "equipe,joueur,nom,buts,tirs\nA,5,Martin,2,4\nA,7,,1,1\n"
    fouls = "equipe,joueur,exclusions\nA,5,2\nA,9,1\n"
    rows, errors = box_score.parse_files([('buts.csv', goals), ('fautes.csv', fouls)])
    assert errors == []
    by = {r['joueur']: r for r in rows}
    assert by['5'] == {'equipe': 'A', 'joueur': '5', 'nom': 'Martin', 'buts': 2, 'tirs': 4, 'exclusions': 2}
    assert set(by) == {'5', '7', '9'}
    # Même fichier réimporté : valeurs égales, aucun doublon ni erreur.
    rows, errors = box_score.parse_files([('buts.csv', goals), ('buts (1).csv', goals)])
    assert errors == [] and len(rows) == 2
    # Le fichier complémentaire SANS colonne buts est bien reconnu comme feuille de totaux (pas comme journal).
    assert box_score.is_box_score(fouls) and box_score.is_box_score("Team;Cap;Saves\nNice;1;9\n")
    assert not box_score.is_box_score("equipe,joueur,minutes\nA,5,24\n")


def test_same_player_in_two_files_with_different_values_is_not_guessed():
    rows, errors = box_score.parse_files([('a.csv', "equipe,joueur,buts\nA,5,2\n"),
                                          ('b.csv', "equipe,joueur,buts,exclusions\nA,5,3,1\n")])
    assert rows == [{'equipe': 'A', 'joueur': '5', 'nom': '', 'buts': 2}]
    assert 'valeurs différentes' in errors[0] and 'buts 2 / 3' in errors[0]
    rows, errors = box_score.parse_files([('a.csv', "equipe,joueur,buts\nA,5,3\n"),
                                          ('b.csv', "equipe,joueur,tirs\nA,5,2\n")])
    assert rows == [{'equipe': 'A', 'joueur': '5', 'nom': '', 'buts': 3}] and 'buts > tirs' in errors[0]


def test_discrepancies_with_partial_coding_are_explained():
    """P2-83 : feuille du match entier, codage d'une seule période -> écarts dits possiblement dus au codage incomplet."""
    rows, _ = box_score.parse_files([('feuille.csv', SHEET)], team_aliases('Nice', 'Lille'))
    coded, _ = ev.load_events('periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n')
    names = {'A': 'Nice', 'B': 'Lille'}
    msgs = box_score.compare_with_coding(rows, coded, names)
    html = box_score.render_html(rows, names, msgs, ev.missing_regular_periods(coded))
    assert msgs and 'id="boxPartialCoding"' in html and 'Périodes 2, 3, 4 sans événement codé' in html
    assert 'boxPartialCoding' not in box_score.render_html(rows, names, msgs, [])
    assert 'boxPartialCoding' not in box_score.render_html(rows, names, [], [2, 3, 4])  # aucun écart : rien à expliquer


def test_impossible_playing_time_is_flagged_not_corrected():
    """P2-84 : 40 min pour un match de 4 x 8 min, ou secondes saisies comme des minutes -> signalé."""
    sheet = "equipe,joueur,buts,minutes\nA,5,1,40\nA,6,0,24:35\nB,3,0,1475\n"
    rows, errors = box_score.parse_files([('f.csv', sheet)])
    assert not errors and next(r for r in rows if r['joueur'] == '5')['minutes'] == 40  # valeur gardée telle quelle
    names = {'A': 'Nice', 'B': 'Lille'}
    msgs = box_score.minutes_checks(rows, names)
    assert any(m.startswith('Nice #5 : 40 min') and '(38 min' in m for m in msgs)
    assert any(m.startswith('Lille #3 : 1475 min') for m in msgs) and any(m.startswith('Lille : 1475 min') for m in msgs)
    assert not any('#6' in m for m in msgs)
    assert box_score.minutes_checks(rows, names, period_s=600, overtime_s=300) != msgs  # durée du match prise en compte
    assert 'id="boxMinutesCheck"' in box_score.render_html(rows, names, [], None, msgs)
    assert 'boxMinutesCheck' not in box_score.render_html(rows, names, [], None, [])


def test_side_by_side_official_sheet_is_split_per_team():
    """P2-86 : feuille officielle aux deux équipes côte à côte (séparées par une colonne vide ou non)."""
    from analytics.box_score import parse_files
    aliases = {'granville': 'A', 'nantes': 'B'}
    sheet = ("Championnat N1;;;;;;;;\nGranville;;;;;Nantes;;;\nBonnet;Nom;Buts;Tirs;;Bonnet;Nom;Buts;Tirs\n"
             "1;Alice;2;5;;1;Zoé;1;3\n2;Bea;0;1;;3;Yva;4;6\nTotal;;2;6;;Total;;5;9\n")
    rows, errors = parse_files([('feuille.csv', sheet)], aliases)
    assert not errors
    got = {(r['equipe'], r['joueur']): (r['nom'], r['buts'], r['tirs']) for r in rows}
    assert got == {('A', '1'): ('Alice', 2, 5), ('A', '2'): ('Bea', 0, 1),
                   ('B', '1'): ('Zoé', 1, 3), ('B', '3'): ('Yva', 4, 6)}
    # Sans colonne vide, tableau B plus court ; le nom du fichier (« A.csv ») ne donne pas l'équipe des deux tableaux.
    sheet = "Granville,,,,Nantes,,,\nCap,Player,G,Sh,Cap,Player,G,Sh\n1,Alice,2,5,1,Zoé,1,3\n4,Lou,1,1,,,,\n"
    rows, errors = parse_files([('A.csv', sheet)], aliases)
    assert not errors and sorted((r['equipe'], r['joueur'], r['buts']) for r in rows) == [
        ('A', '1', 2), ('A', '4', 1), ('B', '1', 1)]
    rows, errors = parse_files([('A.csv', "Bonnet;Buts;;Bonnet;Buts\n1;2;;1;3\n")], aliases)
    assert not rows and len(errors) == 2 and all('au-dessus de chaque tableau' in e for e in errors)


def test_duplicated_stat_column_is_refused_not_overwritten():
    """P2-86 : avant, la 2e colonne « Buts » écrasait la 1re (valeurs d'un autre tableau prêtées à la joueuse)."""
    from analytics.box_score import parse_files
    rows, errors = parse_files([('A.csv', "Cap;Buts;Buts\n1;2;3\n")])
    assert not rows and 'colonnes en double (buts)' in errors[0]


def test_goals_by_situation_compared_with_coding_only_when_situations_are_coded():
    # P2-112 : buts en supériorité / penalty / contre-attaque de la feuille comparés au codage, au total d'équipe.
    sheet = 'equipe,joueur,buts,tirs,buts_sup,tirs_sup,buts_pen,tirs_pen\nA,5,2,3,2,2,0,0\nA,7,1,1,,,1,1\n'
    rows, errors = box_score.parse_files([('f.csv', sheet)])
    assert not errors, errors
    names = {'A': 'Nice', 'B': 'Lille'}
    header = 'periode,chrono,equipe,joueur,type,issue,situation\n'
    # Situations non codées : aucun écart par situation inventé.
    coded, _ = ev.load_events(header + '1,7:00,A,5,tir,but,\n1,6:00,A,5,tir,but,\n1,5:00,A,7,tir,but,\n'
                              '1,4:00,A,5,tir,arret,\n')
    assert not any('en supériorité' in m or 'en penalty' in m for m in box_score.compare_with_coding(rows, coded, names))
    # Situations codées : un seul but en supériorité au codage pour deux sur la feuille -> signalé.
    coded, _ = ev.load_events(header + '1,7:00,A,5,tir,but,superiorite\n1,6:00,A,5,tir,but,jeu_place\n'
                              '1,5:00,A,7,tir,but,penalty\n1,4:00,A,5,tir,arret,\n')
    msgs = box_score.compare_with_coding(rows, coded, names)
    assert 'Nice : 2 buts en supériorité sur la feuille importée, 1 dans le codage.' in msgs
    assert not any('en penalty' in m for m in msgs)
    # Case vide pour #7 : plus de buts en supériorité au codage que sur la feuille = total partiel, non signalé.
    coded, _ = ev.load_events(header + '1,7:00,A,5,tir,but,superiorite\n1,6:00,A,5,tir,but,superiorite\n'
                              '1,5:00,A,7,tir,but,superiorite\n1,4:00,A,5,tir,arret,\n')
    msgs = box_score.compare_with_coding(rows, coded, names)
    assert not any('en supériorité' in m for m in msgs)
    assert 'Nice : 1 but en penalty sur la feuille importée, 0 dans le codage.' in msgs


def test_shots_by_situation_compared_only_when_missed_shots_are_coded():
    # P2-112 : tirs en supériorité comparés seulement si le codage contient des tirs non marqués.
    rows, errors = box_score.parse_files([('f.csv', 'equipe,joueur,buts,tirs,buts_sup,tirs_sup\nA,5,1,3,1,3\n')])
    assert not errors, errors
    header = 'periode,chrono,equipe,joueur,type,issue,situation\n'
    coded, _ = ev.load_events(header + '1,7:00,A,5,tir,but,superiorite\n')
    assert not any(re.search(r'\btirs? en supériorité', m) for m in box_score.compare_with_coding(rows, coded))
    coded, _ = ev.load_events(header + '1,7:00,A,5,tir,but,superiorite\n1,6:00,A,5,tir,arret,superiorite\n'
                              '1,5:00,A,5,tir,arret,jeu_place\n')
    msgs = box_score.compare_with_coding(rows, coded, {'A': 'Nice', 'B': 'Lille'})
    assert 'Nice : 3 tirs en supériorité sur la feuille importée, 2 dans le codage.' in msgs
    assert not any(re.search(r'\bbuts? en supériorité', m) for m in msgs)


def test_situation_goals_also_read_from_possessions_like_the_report():
    # P1-158 : situation portée par la seule possession 6c5 « but » (tir « but » codé jeu placé, hors fenêtre d'héritage
    # impossible ici : situation explicite) -> 2 buts en supériorité comme dans le rapport, aucun faux écart.
    rows, errors = box_score.parse_files([('f.csv', 'equipe,joueur,buts,tirs,buts_sup\nA,5,2,2,2\n')])
    assert not errors, errors
    header = 'periode,chrono,equipe,joueur,type,issue,situation\n'
    coded, _ = ev.load_events(header + '1,7:10,A,,possession,but,superiorite\n1,7:00,A,5,tir,but,jeu_place\n'
                              '2,7:10,A,,possession,but,superiorite\n2,7:00,A,5,tir,but,jeu_place\n')
    S = ev.compute(coded)
    assert S['equipes']['A']['sup_buts'] == 2
    assert not any('en supériorité' in m for m in box_score.compare_with_coding(rows, coded, {'A': 'Nice', 'B': 'Lille'}))
    # Possession « but » sans tir « but » dans la période : jamais comptée (plafond du score retenu, P1-154).
    coded, _ = ev.load_events(header + '1,7:10,A,,possession,but,superiorite\n1,7:00,A,5,tir,but,jeu_place\n'
                              '2,7:10,A,,possession,but,superiorite\n2,6:00,A,5,tir,arret,\n')
    msgs = box_score.compare_with_coding(rows, coded, {'A': 'Nice', 'B': 'Lille'})
    assert 'Nice : 2 buts en supériorité sur la feuille importée, 1 dans le codage.' in msgs
