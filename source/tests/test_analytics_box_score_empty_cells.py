"""P1-145 : feuille de totaux — cases « - » / « DNP » (non renseignées) et messages d'erreur lisibles."""
from analytics import box_score

SHEET = ("Nice\nCap,Name,G,Sh,MIN\n"
         "1,Anna,-,–,DNP\n"        # n'a pas joué / tirets : ligne gardée, rien lu comme 0
         "4,Bea,1,3,\n"
         "7,Clo,3/5,,\n"           # buts et tirs dans une case « G »
         "8,Dee,x,,\n"
         "10,Fay,1,2,7:75\n")


def test_dash_and_dnp_cells_are_not_recorded_and_errors_are_readable():
    rows, errors = box_score.parse_files([("f.csv", SHEET)], aliases={'nice': 'A', 'lille': 'B'})
    assert rows == [{'equipe': 'A', 'joueur': '1', 'nom': 'Anna'},
                    {'equipe': 'A', 'joueur': '4', 'nom': 'Bea', 'buts': 1, 'tirs': 3}], rows
    assert len(errors) == 3, errors
    assert not any('could not convert' in e for e in errors), errors   # plus de message Python brut
    assert 'buts « 3/5 »' in errors[0] and 'G/Sh' in errors[0]
    assert 'buts « x »' in errors[1]
    assert 'min « 7:75 »' in errors[2] and 'nombre ≥ 0' in errors[2]
    # Totaux d'équipe : la ligne aux tirets ne compte pas pour 0 tir mesuré de plus, seulement les valeurs lues.
    assert box_score.team_totals(rows)['A']['buts'] == 1


def test_unread_box_score_columns_are_listed_p2_108():
    from analytics.app_bridge import IGNORED_PREFIX
    ignored = []
    rows, errors = box_score.parse_files([("f.csv", "Nice\nCap,Name,G/Sh,AS,TF,Remarques\n1,Anna,1/2,0,1,ok\n")],
                                         aliases={'nice': 'A'}, ignored=ignored)
    assert not errors and rows[0]['buts'] == 1 and rows[0]['passes_dec'] == 0
    assert ignored == [f"{IGNORED_PREFIX} — f.csv : « TF », « Remarques »"], ignored
    # Colonne combinée non relue car buts/tirs séparés présents : choix voulu, non listée.
    ignored = []
    box_score.parse_files([("A.csv", "Cap,G/Sh,Goals,Shots\n1,1/2,1,2\n")], ignored=ignored)
    assert ignored == []


def test_combined_goals_shots_cell_dash_dnp_and_of():
    got = {}
    for cell in ('—', 'DNP', '2 of 5', '2 sur 5', '2/5 (1)'):
        rows, errors = box_score.parse_files([("A.csv", f"A\nCap,G/Sh\n1,{cell}\n")])
        got[cell] = (rows[0].get('buts'), rows[0].get('tirs')) if rows else errors[0]
    assert got['—'] == got['DNP'] == (None, None)            # non renseignée, ligne gardée
    assert got['2 of 5'] == got['2 sur 5'] == (2, 5)
    assert 'illisible' in got['2/5 (1)']                      # case composée ambiguë : refusée, jamais devinée
