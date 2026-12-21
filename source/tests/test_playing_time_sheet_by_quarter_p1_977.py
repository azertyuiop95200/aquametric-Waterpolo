"""P1-977 : feuille par joueuse « Bonnet ; Nom ; Q1 ; … ; Q4 » dont la statistique est dite (nom du fichier, de l'onglet, titre) mais non lue :
avant, la raison donnée était fausse (« la feuille ne dit pas de quelle statistique il s'agit »). Quart absent, case illisible, temps de jeu seul (jamais
une feuille de totaux, P2-82) : la vraie raison et la façon de l'écrire. Rien n'est compté de plus."""
import csv
import html
import io

from analytics import quarter_columns
from tests.test_match_in_several_sheets_p0_944 import _book, _import, client  # noqa: F401  (fixture)

GOALS = 'Équipe;Bonnet;Nom;Buts\nGranville;5;Ana;2\nCherbourg;4;Eva;1\n'
TIME = 'Équipe;Bonnet;Nom;Q1;Q2;Q3;Q4\nGranville;5;Ana;8;8;6;7,5\nCherbourg;4;Eva;8;5;8;8\n'
UNNAMED = 'ne dit pas de quelle statistique'


def _rows(found):
    return {r['joueur']: (r['minutes'], r['buts']) for r in csv.DictReader(io.StringIO(found['box']))}


def test_name_of_the_statistic():
    assert quarter_columns._stat('Temps de jeu') == quarter_columns._stat('Temps de jeu par quart-temps') == 'minutes'
    assert quarter_columns._stat('Minutes jouées Granville', {'granville': 'A'}) == 'minutes'
    assert quarter_columns._stat('Exclusions par quart-temps') == 'exclusions' and quarter_columns._stat('Quart-temps') == ''


def test_playing_time_alone_said_never_counted(client):  # noqa: F811
    for files in ([('Temps de jeu.csv', TIME)], [('stats.csv', 'Temps de jeu par quart-temps\n' + TIME)]):
        found, page = _import(client, files)
        assert found is None and 'temps de jeu par quart-temps seul, non lu' in html.unescape(page) and UNNAMED not in html.unescape(page)
    for files in ([('buts.csv', GOALS), ('Temps de jeu.csv', TIME)], [('m.xlsx', _book(Buts=GOALS, **{'Temps de jeu': TIME}))]):
        found, page = _import(client, files)
        assert _rows(found) == {'5': ('', '2'), '4': ('', '1')} and '« Temps de jeu Q1 »' in html.unescape(page)


def test_unreadable_cell_or_missing_quarter_said(client):  # noqa: F811
    bad = 'Équipe;Bonnet;Nom;Q1;Q2;Q3;Q4\nGranville;5;Ana;1;0;1 ?;1\nCherbourg;4;Eva;1;0;0;0\n'
    found, page = _import(client, [('Buts.csv', bad)])
    assert found is None and "une case n'est ni un nombre ni un temps" in html.unescape(page) and UNNAMED not in html.unescape(page)
    three = 'Équipe;Bonnet;Nom;Q1;Q2;Q3\nGranville;5;Ana;1;0;1\nCherbourg;4;Eva;1;0;0\n'
    found, page = _import(client, [('Buts.csv', three)])
    assert found is None and 'quart 4 absent' in page and UNNAMED not in html.unescape(page)


def test_stacked_tables_with_playing_time(client):  # noqa: F811
    """« Buts », « Exclusions », puis « Temps de jeu » empilés : les deux premiers lus, le temps de jeu dit (avant : ses lignes rejetées « équipe
    « Temps de jeu » inconnue », « déjà présente »)."""
    block = 'Équipe;Bonnet;Nom;Q1;Q2;Q3;Q4\nGranville;5;Ana;{}\nCherbourg;4;Eva;{}\n'
    text = ('Buts\n' + block.format('1;0;1;0', '0;1;0;0') + '\nExclusions\n' + block.format('1;0;0;0', '0;0;1;1')
            + '\nTemps de jeu\n' + block.format('8;8;6;7', '8;5;8;8'))
    found, page = _import(client, [('stats.csv', text)])
    rows = {r['joueur']: (r['buts'], r['exclusions'], r['minutes']) for r in csv.DictReader(io.StringIO(found['box']))}
    assert rows == {'5': ('2', '1', ''), '4': ('1', '2', '')}
    assert 'tableau « Temps de jeu » : temps de jeu par quart-temps seul, non lu' in html.unescape(page) and 'inconnue' not in html.unescape(page)
