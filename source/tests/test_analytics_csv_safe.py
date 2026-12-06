"""P1-163 : les CSV téléchargés n'exécutent jamais un nom importé comme formule (Excel / LibreOffice / Sheets)."""
import csv
import io

from analytics.app_bridge import merge_csv_files
from analytics.csv_safe import safe_cell, safe_row
from analytics.events import compute
from analytics.stats_export import periods_csv, players_csv, teams_csv


def test_formula_cells_get_a_leading_apostrophe():
    assert safe_cell('=HYPERLINK("http://x")') == '\'=HYPERLINK("http://x")'
    assert safe_cell('@SUM(1)') == "'@SUM(1)"
    assert safe_cell('+cmd') == "'+cmd"
    assert safe_cell('-2+3') == "'-2+3"
    assert safe_cell('\tA') == "'\tA"


def test_numbers_and_plain_text_are_unchanged():
    assert safe_row(['-3', '+1.5', '-0,5', 'Dupont', '', None, 7, -2.0]) == ['-3', '+1.5', '-0,5', 'Dupont', '', None, 7, -2.0]


def test_player_and_team_exports_neutralise_imported_formulas():
    text, events, errors, _ = merge_csv_files([('a.csv', 'periode,chrono,equipe,joueur,type,issue\n'
                                                         '1,7:00,A,"=HYPERLINK(""http://x"")",tir,but\n'
                                                         '1,6:00,B,@SUM(1),tir,arret\n')])
    assert not errors
    S = compute(events, team_names={'A': '=Equipe', 'B': 'Rivales'})
    cells = [c for out in (players_csv(S), teams_csv(S), periods_csv(S))
             for row in csv.reader(io.StringIO(out)) for c in row]
    assert not [c for c in cells if c[:1] in ('=', '@', '+')]
    assert '\'=HYPERLINK("http://x")' in cells and "'@SUM(1)" in cells and "'=Equipe" in cells
