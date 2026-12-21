"""P2-978 : « Buts Q1 … Q4 » (ou onglet « Buts » à colonnes Q1 … Q4) dont une case est un bâton « x » / « xx » : avant, la joueuse rejetée pour « buts > tirs »
(raison fausse) ou ses buts perdus. Les bâtons comptent comme dans les autres feuilles par quart (P0-969) ; tout autre texte reste refusé."""
import csv
import io

from tests.test_match_in_several_sheets_p0_944 import _book, _import, client  # noqa: F401  (fixture)

SHOTS = 'Équipe;Bonnet;Nom;Tirs\nGranville;5;Ana;4\nCherbourg;4;Eva;1\n'


def _goals(found):
    return {r['joueur']: r['buts'] for r in csv.DictReader(io.StringIO(found['box']))}


def test_tally_marks_in_quarter_columns(client):  # noqa: F811
    tab = 'Équipe;Bonnet;Nom;Q1;Q2;Q3;Q4\nGranville;5;Ana;1;0;x;1\nCherbourg;4;Eva;1;0;0;0\n'
    assert _goals(_import(client, [('m.xlsx', _book(Tirs=SHOTS, Buts=tab))])[0]) == {'5': '3', '4': '1'}
    named = 'Équipe;Bonnet;Nom;Buts Q1;Buts Q2;Buts Q3;Buts Q4\nGranville;5;Ana;1;;xx;1\nCherbourg;4;Eva;1;0;0;0\n'
    assert _goals(_import(client, [('stats.csv', named)])[0]) == {'5': '4', '4': '1'}


def test_other_text_never_counted(client):  # noqa: F811
    named = 'Équipe;Bonnet;Nom;Buts Q1;Buts Q2;Buts Q3;Buts Q4\nGranville;5;Ana;1;;1 ?;1\nCherbourg;4;Eva;1;0;0;0\n'
    found, page = _import(client, [('stats.csv', named)])
    assert '5' not in _goals(found) and '« 1 + 1 ? + 1 » : doit être un entier' in page
