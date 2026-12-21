"""P2-678 : case type qui dit déjà l'issue (ou la situation) du tir, contredite par la colonne issue (ou situation) :
« Tir - Hors cadre » + « Arrêt », « Tir 6c5 - But » + « Hors cadre », « Fastbreak goal » + situation « 6c5 ». Avant :
« type inconnu » (rien à corriger visible) ; désormais refus motivé qui nomme les deux valeurs. Jamais tranché."""
import pytest

from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _read(label, issue='', situation=''):
    _, rows, errors, _ = merge_csv_files(
        [("pbp.csv", (HEADER + f"1,7:00,A,5,{label},{issue},{situation}\n").encode())], conflicts=[])
    return [(r['type'], r['issue'], r['situation']) for r in rows], errors


@pytest.mark.parametrize('label,issue,cell_value,column_value', [
    ('Tir - Hors cadre', 'Arrêt', 'hors_cadre', 'arret'),
    ('Tir - Poteau', 'But', 'poteau', 'but'),
    ('Tir 6c5 - But', 'Hors cadre', 'but', 'hors_cadre'),
    ('Tir - But', 'Arrêt', 'but', 'arret'),
    ('Backhand Shot Saved', 'Goal', 'arret', 'but'),
    ('Fastbreak goal', 'Arrêt', 'but', 'arret'),
])
def test_issue_contradiction_refused_with_reason(label, issue, cell_value, column_value):
    rows, errors = _read(label, issue)
    assert rows == [] and len(errors) == 1
    assert 'type inconnu' not in errors[0]
    assert f'(issue {cell_value}) contredit la colonne issue « {column_value} »' in errors[0]


@pytest.mark.parametrize('label', ['Fastbreak goal', 'Shot - Goal - Counter'])
def test_situation_contradiction_refused_with_reason(label):
    rows, errors = _read(label, '', '6c5')
    assert rows == [] and len(errors) == 1
    assert '(situation contre_attaque) contredit la colonne situation « superiorite »' in errors[0]


@pytest.mark.parametrize('label,issue,expected', [
    ('Tir - Hors cadre', '', ('tir', 'hors_cadre', 'jeu_place')),
    ('Tir - Hors cadre', 'Hors cadre', ('tir', 'hors_cadre', 'jeu_place')),
    ('Tir 6c5 - But', '', ('tir', 'but', 'superiorite')),
    ('Fastbreak goal', 'But', ('tir', 'but', 'contre_attaque')),
])
def test_consistent_cells_still_read(label, issue, expected):
    assert _read(label, issue) == ([expected], [])
