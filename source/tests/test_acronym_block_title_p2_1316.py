"""P2-1316 : feuille de totaux par joueuse dont les blocs sont titrés par le SIGLE du club (« LUC », « Statistiques GWP (bleus) »), ou
feuille par quart nommée « Buts LUC.csv », pour un match saisi avec les noms COMPLETS : avant, « colonne equipe absente » / feuille non
lue. Même règle que P2-1311 : sigle en majuscules, initiales exactes d'une seule équipe ; jamais pour un match saisi « Lille – Granville »."""
from analytics import box_score, quarter_columns
from analytics.app_bridge import acronym_sides, team_aliases

FULL = team_aliases('Lille Université Club', 'Granville Water Polo')
SHORT = team_aliases('Lille', 'Granville')


def test_acronym_sides():
    assert acronym_sides('Buts LUC', FULL) == {'luc': 'A'}
    assert acronym_sides('Statistiques GWP', FULL) == {'gwp': 'B'}
    assert acronym_sides('Buts luc', FULL) == {}
    assert acronym_sides('Buts LUC', SHORT) == {}


def test_block_titles_with_acronym():
    for first, second in (('LUC', 'GWP'), ('Statistiques LUC', 'Statistiques GWP (bleus)'), ('L.U.C.', 'GWP - bonnets bleus')):
        sheet = f'{first}\nbonnet;nom;buts;tirs\n7;Dupont;2;4\n\n{second}\nbonnet;nom;buts;tirs\n4;Roux;1;3\n'
        rows, errors = box_score.parse_files([('f.csv', sheet)], FULL)
        assert errors == [], (first, errors)
        assert [(r['equipe'], r['joueur'], r['buts']) for r in rows] == [('A', '7', 2), ('B', '4', 1)]
        _, errors = box_score.parse_files([('f.csv', sheet)], SHORT)
        assert errors  # sans nom complet : jamais deviné


def test_quarter_sheet_named_with_acronym():
    sheet = 'bonnet;nom;Q1;Q2;Q3;Q4\n7;Dupont;1;0;1;0\n'
    for name, side in (('Buts LUC.csv', 'A'), ('GWP exclusions.csv', 'B')):
        text, said = quarter_columns.convert(name, sheet, FULL)
        rows, errors = box_score.parse_files([(name, text)], FULL)
        assert errors == [] and said == []
        stat = 'exclusions' if 'exclusions' in name else 'buts'
        assert [(r['equipe'], r['joueur'], r[stat]) for r in rows] == [(side, '7', 2)]
    assert quarter_columns.convert('Buts LUC.csv', sheet, SHORT) is None
    assert quarter_columns.convert('Buts luc.csv', sheet, FULL) is None
