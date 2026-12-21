"""P1-286 : une case « inf » / « 1e999 » / « nan » d'une feuille de totaux était acceptée par float() : OverflowError
(erreur 500 de l'import) ou valeur absurde (minutes infinies). Refusée comme toute case illisible, ligne signalée."""
import pytest

from analytics import box_score


@pytest.mark.parametrize('cell', ['inf', '1e999', 'nan', '-inf'])
@pytest.mark.parametrize('column', ['buts', 'minutes'])
def test_non_finite_cell_is_rejected_not_crashing(cell, column):
    sheet = f"equipe,joueur,{column}\nA,4,{cell}\nA,5,2\n"
    rows, errors = box_score.parse_files([('f.csv', sheet)])
    assert [r['joueur'] for r in rows] == ['5']
    assert len(errors) == 1 and errors[0].startswith('f.csv, ligne 2 :') and cell in errors[0]
    box_score.render_html(rows, {'A': 'Nice', 'B': 'Lille'}, None, None, box_score.minutes_checks(rows))
