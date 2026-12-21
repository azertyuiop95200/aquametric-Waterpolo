"""P2-979 : « Q1 B ; Q1 T ; Q1 E … » (buts, tirs, exclusions par quart, lettres d'une feuille de match) : la colonne « E » était « non lue ». Lue comme
exclusions seulement à côté de « B » et « T » ; seule, elle reste non lue (rien n'est deviné)."""
import csv
import io

from analytics import quarter_columns
from tests.test_match_in_several_sheets_p0_944 import _import, client  # noqa: F401  (fixture)

HEAD = 'Équipe;Bonnet;Nom;' + ';'.join(f'Q{q} B;Q{q} T;Q{q} E' for q in (1, 2, 3, 4)) + '\n'


def test_letter_e_beside_b_and_t(client):  # noqa: F811
    text = HEAD + 'Granville;5;Ana;1;2;0;0;1;1;1;1;0;0;0;1\nCherbourg;4;Eva;1;1;0;0;0;0;0;1;1;1;2;0\n'
    found, _ = _import(client, [('stats.csv', text)])
    rows = {r['joueur']: (r['buts'], r['tirs'], r['exclusions']) for r in csv.DictReader(io.StringIO(found['box']))}
    assert rows == {'5': ('2', '4', '2'), '4': ('2', '4', '1')}


def test_letter_e_alone_not_guessed():
    text = 'Équipe;Bonnet;Nom;Buts;Q1 E;Q2 E;Q3 E;Q4 E\nGranville;5;Ana;2;0;1;0;1\n'
    assert 'Exclusions Q1' not in quarter_columns.tidy(text)
