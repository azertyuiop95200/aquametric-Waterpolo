"""P1-976 : temps de jeu écrit PAR QUART (« Temps de jeu Q1 … Q4 », « Q1 Temps de jeu », min:s) : avant, colonnes « non lues » et temps de jeu absent du
rapport. Additionné si les quatre quarts y sont ; une case illisible laisse les colonnes non lues (la ligne et ses buts sont gardés)."""
import csv
import io

from tests.test_match_in_several_sheets_p0_944 import _import, client  # noqa: F401  (fixture)

HEAD = 'Équipe;Bonnet;Nom;Buts;{0} Q1;{0} Q2;{0} Q3;{0} Q4\n'


def _rows(found):
    return {r['joueur']: (r['minutes'], r['buts']) for r in csv.DictReader(io.StringIO(found['box']))}


def test_minutes_by_quarter_added(client):  # noqa: F811
    found, _ = _import(client, [('stats.csv', HEAD.format('Temps de jeu') + 'Granville;5;Ana;2;8;8;6;7\nCherbourg;4;Eva;1;8;5;8;\n')])
    assert _rows(found) == {'5': ('29.0', '2'), '4': ('21.0', '1')}
    found, _ = _import(client, [('stats.csv', HEAD.format('Minutes') + 'Granville;5;Ana;2;8:00;7:30;6:00;7:15\nCherbourg;4;Eva;1;8;5;8;8\n')])
    assert _rows(found) == {'5': ('28.75', '2'), '4': ('29.0', '1')}
    flipped = 'Équipe;Bonnet;Nom;Buts;Q1 Temps de jeu;Q2 Temps de jeu;Q3 Temps de jeu;Q4 Temps de jeu\nGranville;5;Ana;2;8;8;6;7\nCherbourg;4;Eva;1;8;5;8;8\n'
    assert _rows(_import(client, [('stats.csv', flipped)])[0]) == {'5': ('29.0', '2'), '4': ('29.0', '1')}


def test_unreadable_or_incomplete_quarters_never_lose_the_goals(client):  # noqa: F811
    bad, page = _import(client, [('stats.csv', HEAD.format('Temps de jeu') + 'Granville;5;Ana;2;8;x;6;7\nCherbourg;4;Eva;1;8;5;8;8\n')])
    assert _rows(bad) == {'5': ('', '2'), '4': ('', '1')} and '« Temps de jeu Q2 »' in page
    three = 'Équipe;Bonnet;Nom;Buts;Temps de jeu Q1;Temps de jeu Q2;Temps de jeu Q3\nGranville;5;Ana;2;8;8;6\nCherbourg;4;Eva;1;8;5;8\n'
    found, page = _import(client, [('stats.csv', three)])
    assert _rows(found) == {'5': ('', '2'), '4': ('', '1')} and '« Temps de jeu Q3 »' in page  # jamais un match de trois quarts


def test_written_total_kept_and_difference_said(client):  # noqa: F811
    text = 'Équipe;Bonnet;Nom;Buts;Temps de jeu;Temps de jeu Q1;Temps de jeu Q2;Temps de jeu Q3;Temps de jeu Q4\nGranville;5;Ana;2;29;8;8;6;7\nCherbourg;4;Eva;1;28;8;5;8;8\n'
    found, page = _import(client, [('stats.csv', text)])
    assert _rows(found) == {'5': ('29.0', '2'), '4': ('28.0', '1')}
    assert 'min 28 au total, mais 29 en additionnant les quarts' in page
