"""P2-1211 : comparatif du tableau d'équipes importé — « Arrêts % » (arrêts / (arrêts + buts adverses)) comme ses points clés
(P2-1199) ; avant, seulement dans les points clés. Absent si le tableau ne donne pas les arrêts (jamais 0)."""
from analytics import team_sheet

NAMES = {'A': 'Caen', 'B': 'Sète'}


def test_save_rate_row_after_saves():
    sheet = {'A': {'buts': 11, 'tirs': 30, 'arrets': 9}, 'B': {'buts': 9, 'tirs': 25, 'arrets': 6}}
    html = team_sheet.comparison_html(sheet, NAMES)
    assert "Arrêts % (arrêts / (arrêts + buts de l&#x27;adversaire))" in html or "Arrêts % (arrêts / (arrêts + buts de l'adversaire))" in html
    i_saves, i_rate = html.index('Arrêts gardienne'), html.index('Arrêts % (')
    assert i_saves < i_rate
    assert '50 %' in html[i_saves:]  # Caen : 9 / (9 + 9)
    assert '35 %' in html[i_saves:]  # Sète : 6 / (6 + 11), arrondi comme les points clés


def test_no_row_without_saves():
    sheet = {'A': {'buts': 11, 'tirs': 30}, 'B': {'buts': 9, 'tirs': 25}}
    assert 'Arrêts %' not in team_sheet.comparison_html(sheet, NAMES)
