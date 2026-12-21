"""P1-982 : case « ✓✓ » / « ✔ » dans une statistique : effacée par la translittération, elle était lue comme une case VIDE — buts perdus sans un mot.
Feuille de totaux : refusée avec la raison, comme « x » (P1-908 : sens incertain). Colonnes par quart (« Q1 ; … ; Q4 », P0-969) : comptée comme bâton, comme
« x »."""
from analytics import box_score, quarter_columns


def test_check_marks_never_read_as_empty():
    for cell in ('✓✓', '✓', '✔ ✔', '×'):
        rows, errors = box_score.parse_files([('f.csv', f'equipe;joueur;buts;tirs\nA;5;{cell};4\nB;4;1;3\n')])
        assert [r['joueur'] for r in rows] == ['4'] and f'« {cell} »' in errors[0]
    assert box_score._empty_cell('-') and box_score._empty_cell('') and not box_score._empty_cell('✓')


def test_check_marks_in_quarter_columns_are_tallies():
    assert quarter_columns._count('✓✓') == 2 and quarter_columns._count('x') == 1 and quarter_columns._count('') is None
