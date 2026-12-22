"""P2-1212 : tableur d'équipes de l'appli réimporté (« Réussite au tir % », « Arrêts % ») : ces lignes étaient dites
« indicateur non reconnu, ignoré » ; ce sont des taux, recalculés à partir des totaux — dit comme tel. Totaux inchangés."""
from analytics import team_sheet

CSV = ("indicateur,Caen,Sète\nButs,6,3\nTirs,13,9\nRéussite au tir %,46,33\nArrêts gardienne,9,6\n"
       "Arrêts % (arrêts / (arrêts + buts de l'adversaire)),75,50\nPossessions,30,28\n")


def test_percent_rows_said_recomputed_not_unknown():
    r = team_sheet.read_team_sheet(CSV, {'caen': 'A', 'sète': 'B', 'sete': 'B'})
    assert r['A'] == {'buts': 6, 'tirs': 13, 'arrets': 9} and r['B'] == {'buts': 3, 'tirs': 9, 'arrets': 6}
    assert "« Réussite au tir % » (46 / 33) : pourcentage non importé (taux recalculé à partir des totaux du tableau)" in r['non_lus']
    assert sum('pourcentage non importé' in m for m in r['non_lus']) == 2
    assert "« Possessions » (30 / 28) : indicateur non reconnu, ignoré" in r['non_lus']
