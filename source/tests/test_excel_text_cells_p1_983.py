"""P1-983 : CSV dont les cases sont écrites « ="2" » (export qui force le texte dans Excel) ou « '2 » (apostrophe de saisie) : avant, « doit être un entier »
(ligne refusée, buts compris) ou journal entier refusé (« periode illisible « ="1" » »). Ramenées à leur valeur."""
import csv
import io

from analytics.bundle import excel_text_cells
from tests.test_match_in_several_sheets_p0_944 import _import, client  # noqa: F401  (fixture)


def test_cells_unwrapped_and_rest_unchanged():
    assert excel_text_cells('a;b\n="5";\'2\n') == 'a;b\n5;2\n'
    assert excel_text_cells('"Équipe","Buts"\n"A","=""2"""\n') == 'Équipe,Buts\nA,2\n'
    same = "Nom;Note\nAna;l'arbitre a dit =2\n"
    assert excel_text_cells(same) is same


def test_box_sheet_and_journal(client):  # noqa: F811
    box = 'Équipe;Bonnet;Nom;Buts;Tirs\nGranville;="5";="Ana";="2";="4"\nCherbourg;\'4;Eva;\'1;3\n'
    found, _ = _import(client, [('b.csv', box)])
    assert {r['joueur']: (r['nom'], r['buts'], r['tirs']) for r in csv.DictReader(io.StringIO(found['box']))} == {'5': ('Ana', '2', '4'), '4': ('Eva', '1', '3')}
    journal = 'Quart;Chrono;Équipe;Bonnet;Action\n="1";="07:00";Granville;="5";But\n="2";="06:00";Cherbourg;="4";But\n'
    found, _ = _import(client, [('j.csv', journal)])
    actions = list(csv.DictReader(io.StringIO(found['actions'])))
    assert [(a['periode'], a['equipe'], a['joueur'], a['type'], a['issue']) for a in actions] == [('1', 'A', '5', 'tir', 'but'), ('2', 'B', '4', 'tir', 'but')]
