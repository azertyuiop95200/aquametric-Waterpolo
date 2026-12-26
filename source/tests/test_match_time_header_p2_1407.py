"""P2-1407 : journal dont la seule colonne de temps s'appelle « Temps match » (temps depuis le début du match, 0:20 …
31:50, sans colonne période) : colonne non lue, le journal était compté comme une feuille de totaux sans chronologie
(score juste, mais ni périodes, ni supériorités, ni chronologie). Désormais colonne de temps AMBIGUË : le sens est
demandé (jamais deviné) ; déclarée « temps écoulé », elle est ramenée à chaque quart (P1-939)."""
from analytics.app_bridge import AMBIGUOUS_TIME_HEADERS, merge_csv_files, team_aliases

CSV = ("temps_match,equipe,joueur,type,issue\n0:20,A,4,tir,but\n5:10,B,5,tir,arret\n9:30,B,5,tir,but\n"
       "17:00,A,6,tir,hors_cadre\n25:40,A,7,tir,but\n31:50,B,9,tir,but\n")


def test_match_time_headers_are_ambiguous():
    assert {'temps_match', 'temps_de_match', 'match_time', 'game_time'} <= AMBIGUOUS_TIME_HEADERS


def _merge(**options):
    said = []
    _t, rows, errors, _d = merge_csv_files([('j.csv', CSV)], aliases=team_aliases('Granville', 'Lille'),
                                           conflicts=said, **options)
    return rows, errors, said


def test_undeclared_match_time_asks_for_its_meaning():
    rows, errors, _ = _merge()
    assert not rows
    text = ' '.join(errors)
    assert "une colonne « temps » existe mais ne dit pas lequel" in text and 'depuis le début du match' in text


def test_declared_elapsed_match_time_is_split_into_quarters():
    events, errors, said = _merge(time_column='_ecoule')
    assert not errors and any('depuis le début du match' in s for s in said)
    got = [(e['periode'], e['chrono'], e['equipe'], e['issue']) for e in events]
    assert got == [(1, 460, 'A', 'but'), (1, 170, 'B', 'arret'), (2, 390, 'B', 'but'), (3, 420, 'A', 'hors_cadre'),
                   (4, 380, 'A', 'but'), (4, 10, 'B', 'but')]
