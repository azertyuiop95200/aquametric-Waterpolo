"""P2-1272 : colonne équipe remplie ET équipe répétée dans la case joueuse (« LILLE UC #7 », « Granville 4 »). Avant : nom « LILLE UC »
donné à la joueuse 7, joueuse « Granville 4 » distincte du bonnet 4 ; « Lille 5 » sur une ligne Granville attribuée à Granville."""
from analytics.app_bridge import merge_csv_files, team_aliases


def test_same_team_in_player_cell_gives_the_cap():
    text = ("Période;Temps restant;Équipe;Joueuse;Action;Résultat\n1;7:30;LILLE UC;LILLE UC #7;Tir;But\n"
            "1;7:00;Granville;Granville 4;Tir;Arrêt\n1;5:00;A;Lille - Dupont (9);Tir;But\n")
    _, parsed, errors, _ = merge_csv_files([('m.csv', text.encode())], aliases=team_aliases('Lille', 'Granville'))
    assert not errors, errors
    assert [(e['equipe'], e['joueur'], e['nom']) for e in parsed] == [('A', '7', ''), ('B', '4', ''), ('A', '9', 'Dupont')]


def test_other_team_in_player_cell_is_not_attributed():
    text = "Période;Temps restant;Équipe;Joueuse;Action;Résultat\n1;6:00;Granville;Lille 5;Tir;But\n"
    _, parsed, errors, _ = merge_csv_files([('m.csv', text.encode())], aliases=team_aliases('Lille', 'Granville'))
    assert not errors, errors
    (e,) = parsed
    assert (e['equipe'], e['joueur'], e['type'], e['issue']) == ('B', '', 'tir', 'but')  # but gardé, buteuse non attribuée
    assert "« Lille 5 » d'une autre équipe" in e['note']


def test_passer_and_goalkeeper_cells_with_the_team_name():
    text = ("Période;Temps restant;Équipe;Joueuse;Gardienne;Passeuse;Action;Résultat\n"
            "1;7:30;Lille;7;Granville #1;Lille 3;Tir;Arrêt\n"
            "1;7:00;Granville;4;Lille 13;Granville - Martin (5);Tir;But\n"
            "1;6:00;Granville;4;;Lille - Martin (8);Tir;But\n")
    _, parsed, errors, _ = merge_csv_files([('m.csv', text.encode())], aliases=team_aliases('Lille', 'Granville'))
    assert not errors, errors
    got = [(e['equipe'], e['gardienne'], e['nom_gardienne'], e['joueur2'], e['nom_joueur2']) for e in parsed]
    assert got == [('A', '1', '', '3', ''), ('B', '13', '', '5', 'Martin'), ('B', '', '', '', '')]
    assert "passeuse « Lille - Martin (8) » de l'équipe adverse : non attribuée" in parsed[2]['note']
