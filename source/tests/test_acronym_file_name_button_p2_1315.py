"""P2-1315 : sigle seul du club (« LUC », « GWP ») dans un NOM DE FICHIER, un bouton de timeline, la case de type ou la case joueuse,
pour un match saisi avec le nom COMPLET (« Lille Université Club – Granville Water Polo »). Suite de P2-1311 (colonne équipe).
Mêmes conditions : sigle en MAJUSCULES, initiales exactes d'UNE seule équipe ; jamais lu pour un match saisi « Lille – Granville »."""
from analytics import box_score
from analytics.app_bridge import (merge_csv_files, team_aliases, team_and_period_in_name, team_from_name, team_in_player,
                                  upper_words)
from analytics.timeline_xml import _split_team_button
from tests.test_analytics_timeline_xml import _instance, _xml

FULL = team_aliases('Lille Université Club', 'Granville Water Polo')
SHORT = team_aliases('Lille', 'Granville')
HEAD = "bonnet;nom;buts;tirs;exclusions\n"


def test_upper_words():
    assert upper_words('LUC Shot') == {'luc'}
    assert upper_words('Shot - L.U.C.') == {'luc'}
    assert upper_words('Luc tir') == set()


def test_file_names_with_acronym():
    assert team_from_name('LUC.csv', FULL) == 'A'
    assert team_from_name('GWP.csv', FULL) == 'B'
    assert team_and_period_in_name('LUC Q1.csv', FULL) == ('A', '1')
    assert team_and_period_in_name('Stats GWP 20-12-2026.csv', FULL) == ('B', None)
    # jamais deviné : nom court saisi, sigle en minuscules, sigle inconnu
    assert team_from_name('LUC.csv', SHORT) is None
    assert team_from_name('luc.csv', FULL) is None
    assert team_and_period_in_name('luc Q1.csv', FULL) == (None, None)
    assert team_from_name('XYZ.csv', FULL) is None


def test_box_score_files_named_with_acronym():
    files = [("LUC.csv", HEAD + "7;Dupont;2;4;1\n9;Martin;1;3;0\n"), ("GWP.csv", HEAD + "4;Roux;1;5;2\n")]
    rows, errors = box_score.parse_files(files, FULL)
    assert errors == []
    assert sorted((r['equipe'], r['joueur']) for r in rows) == [('A', '7'), ('A', '9'), ('B', '4')]
    rows, errors = box_score.parse_files(files, SHORT)
    assert errors  # sans nom complet : refusé, jamais deviné


def test_timeline_buttons_with_acronym():
    assert _split_team_button('LUC Shot', FULL) == ('A', 'shot')
    assert _split_team_button('Shot - GWP', FULL) == ('B', 'shot')
    assert _split_team_button('Luc Shot', FULL) is None  # pas en majuscules : peut-être un prénom
    assert _split_team_button('LUC Shot', SHORT) is None
    raw = _xml(_instance(100, 'LUC Shot', [('Period', '1'), ('Clock', '7:30'), ('Player', '7'), ('Result', 'Goal')]),
               _instance(130, 'GWP Shot', [('Period', '1'), ('Clock', '7:00'), ('Player', '4'), ('Result', 'Saved')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)], aliases=FULL)
    assert not errors, errors
    assert sorted((e['equipe'], e['joueur'], e['type'], e['issue']) for e in parsed) == [
        ('A', '7', 'tir', 'but'), ('B', '4', 'tir', 'arret')]


def test_player_buttons_and_cells_with_acronym():
    assert team_in_player('LUC #7', FULL) == ('A', '7', '')
    assert team_in_player('GWP 4', FULL) == ('B', '4', '')
    assert team_in_player('LUC #7', SHORT) is None
    raw = _xml(_instance(100, 'LUC #7', [('Period', '1'), ('Clock', '7:30'), ('Action', 'Shot'), ('Result', 'Goal')]),
               _instance(130, 'GWP 4', [('Period', '1'), ('Clock', '7:00'), ('Action', 'Shot'), ('Result', 'Saved')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)], aliases=FULL)
    assert not errors, errors
    assert [(e['equipe'], e['joueur'], e['type'], e['issue']) for e in parsed] == [('A', '7', 'tir', 'but'), ('B', '4', 'tir', 'arret')]
    text = "Période;Temps restant;Joueuse;Action;Résultat\n1;7:30;LUC #7;Tir;But\n1;7:00;GWP 4;Tir;Arrêt\n"
    _, parsed, errors, _ = merge_csv_files([('m.csv', text.encode())], aliases=FULL)
    assert not errors, errors
    assert [(e['equipe'], e['joueur']) for e in parsed] == [('A', '7'), ('B', '4')]


def test_csv_type_cell_with_acronym():
    text = "Période;Temps restant;Action;Résultat;N°\n1;7:30;LUC Tir;But;7\n1;7:00;GWP Tir;Arrêt;4\n"
    _, parsed, errors, _ = merge_csv_files([('m.csv', text.encode())], aliases=FULL)
    assert not errors, errors
    assert [(e['equipe'], e['joueur'], e['type'], e['issue']) for e in parsed] == [('A', '7', 'tir', 'but'), ('B', '4', 'tir', 'arret')]
    _, parsed, errors, _ = merge_csv_files([('m.csv', text.encode())], aliases=SHORT)
    assert not parsed and errors
