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
