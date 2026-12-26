"""P2-1270 : timeline XML à boutons « <club avec sigle> <action> » (« LILLE UC Shot », « Shot Granville WP ») pour un match saisi
« Lille – Granville ». Avant : bouton coupé en « lille » + type « uc shot » (action refusée), « Granville WP Shot » en « wp shot »."""
from analytics.app_bridge import merge_csv_files, team_aliases
from analytics.timeline_xml import _split_team_button
from tests.test_analytics_timeline_xml import _instance, _xml


def test_club_acronym_buttons_are_read_for_the_match_teams():
    raw = _xml(_instance(100, 'LILLE UC Shot', [('Period', '1'), ('Clock', '7:30'), ('Player', '7'), ('Result', 'Goal')]),
               _instance(130, 'Granville WP Shot', [('Period', '1'), ('Clock', '7:00'), ('Player', '4'), ('Result', 'Saved')]),
               _instance(160, 'Exclusion - Lille Université Club', [('Period', '1'), ('Clock', '6:40'), ('Player', '3')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)], aliases=team_aliases('Lille', 'Granville'))
    assert not errors, errors
    got = sorted((e['equipe'], e['joueur'], e['type'], e['issue']) for e in parsed)
    assert got == [('A', '3', 'exclusion', ''), ('A', '7', 'tir', 'but'), ('B', '4', 'tir', 'arret')]


def test_full_team_name_wins_over_its_first_word():
    aliases = team_aliases('Lille', 'Lille Metropole')
    assert _split_team_button('Lille Metropole Shot', aliases) == ('B', 'shot')
    assert _split_team_button('Shot Lille Metropole', aliases) == ('B', 'shot')
    assert _split_team_button('Lille Shot', aliases) == ('A', 'shot')


def test_ambiguous_or_unknown_buttons_are_never_guessed():
    aliases = team_aliases('Lille', 'Granville')
    assert _split_team_button('Natation Shot', aliases) is None
    assert _split_team_button('Shot', aliases) is None
    # « Lille UC » pour « Lille – Lille Metropole » : ambigu -> pas de nom long lu ; le type « uc shot » reste refusé à l'import.
    raw = _xml(_instance(100, 'Lille UC Shot', [('Period', '1'), ('Clock', '7:30'), ('Result', 'Goal')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)], aliases=team_aliases('Lille', 'Lille Metropole'))
    assert not parsed and len(errors) == 1, (parsed, errors)


def test_player_buttons_of_a_team_fill_team_and_cap():
    raw = _xml(_instance(100, 'LILLE UC #7', [('Period', '1'), ('Clock', '7:30'), ('Action', 'Shot'), ('Result', 'Goal')]),
               _instance(130, 'Granville 4', [('Period', '1'), ('Clock', '7:00'), ('Action', 'Shot'), ('Result', 'Saved')]),
               _instance(140, '7 - Lille', [('Period', '1'), ('Clock', '6:30'), ('Action', 'Exclusion')]),
               _instance(150, 'Lille', [('Period', '1'), ('Clock', '6:00'), ('Action', 'Timeout')]),
               _instance(160, 'Paris 3', [('Period', '1'), ('Clock', '5:00'), ('Action', 'Shot'), ('Result', 'Goal')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)], aliases=team_aliases('Lille', 'Granville'))
    got = [(e['equipe'], e['joueur'], e['type'], e['issue']) for e in parsed]
    assert got == [('A', '7', 'tir', 'but'), ('B', '4', 'tir', 'arret'), ('A', '7', 'exclusion', ''), ('A', '', 'temps_mort', '')]
    assert len(errors) == 1 and '« Paris 3 »' in errors[0], errors  # équipe inconnue : jamais devinée


def test_a_button_that_is_a_whole_team_name_stays_a_team():
    raw = _xml(_instance(100, 'Nice 2', [('Period', '1'), ('Clock', '7:30'), ('Action', 'Shot'), ('Result', 'Goal')]),
               _instance(110, 'Nice 2 #5', [('Period', '1'), ('Clock', '7:00'), ('Action', 'Shot'), ('Result', 'Goal')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)], aliases=team_aliases('Nice', 'Nice 2'))
    assert not errors, errors
    assert [(e['equipe'], e['joueur']) for e in parsed] == [('B', ''), ('B', '5')]


def test_csv_type_cell_with_club_acronym_team_name():
    """Même lecture pour un CSV sans colonne équipe, nom de club dans la case de type (P2-367) : « LILLE UC Tir »."""
    text = "Période;Temps restant;Action;Résultat;N°\n1;7:30;LILLE UC Tir;But;7\n1;7:00;Granville WP Tir;Arrêt;4\n"
    _, parsed, errors, _ = merge_csv_files([('m.csv', text.encode())], aliases=team_aliases('Lille', 'Granville'))
    assert not errors, errors
    assert [(e['equipe'], e['joueur'], e['type'], e['issue']) for e in parsed] == [('A', '7', 'tir', 'but'), ('B', '4', 'tir', 'arret')]


def test_csv_without_team_column_reads_the_team_in_the_player_cell():
    text = ("Période;Temps restant;Joueuse;Action;Résultat\n1;7:30;LILLE UC #7;Tir;But\n1;7:00;Granville 4;Tir;Arrêt\n"
            "1;6:00;Paris 3;Tir;But\n")
    _, parsed, errors, _ = merge_csv_files([('m.csv', text.encode())], aliases=team_aliases('Lille', 'Granville'))
    assert [(e['equipe'], e['joueur'], e['type'], e['issue']) for e in parsed] == [('A', '7', 'tir', 'but'), ('B', '4', 'tir', 'arret')]
    assert len(errors) == 1 and 'ligne 4' in errors[0], errors  # « Paris 3 » : équipe inconnue, jamais devinée
    assert 'équipe absente' in errors[0] and 'case de type ou de joueuse' in errors[0], errors


def test_team_name_and_cap_in_the_player_cell_keeps_the_name():
    from analytics.app_bridge import team_in_player
    aliases = team_aliases('Lille', 'Granville')
    assert team_in_player('Lille - Dupont (9)', aliases) == ('A', '9', 'Dupont')
    assert team_in_player('Paris - Dupont (9)', aliases) is None
    assert team_in_player('7 Dupont', aliases) is None
    text = "Période;Temps restant;Joueuse;Action;Résultat\n1;7:30;Lille - Dupont (9);Tir;But\n"
    _, parsed, errors, _ = merge_csv_files([('m.csv', text.encode())], aliases=aliases)
    assert not errors, errors
    assert [(e['equipe'], e['joueur'], e['nom']) for e in parsed] == [('A', '9', 'Dupont')]
