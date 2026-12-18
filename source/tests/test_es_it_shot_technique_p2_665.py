"""P2-665 : techniques de tir des feuilles espagnoles / italiennes (« Tiro de revés », « Vaselina », « Pallonetto »,
« Rovesciata », « Gol de vaselina », « Rete di rovescio ») refusées « type inconnu » alors que « Backhand » / « Lob »
étaient lus : tir + issue, technique en note."""
import pytest

from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _read(label, issue=''):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + f"1,7:00,A,5,{label},{issue},\n").encode())],
                                         conflicts=[])
    return [(r['type'], r['issue'], r['note']) for r in rows], errors


@pytest.mark.parametrize('label,issue,expected', [
    ('Tiro de revés', 'Parado', ('tir', 'arret', 'revers')),
    ('Tiro di rovescio', 'Parata', ('tir', 'arret', 'revers')),
    ('Rovesciata', 'Rete', ('tir', 'but', 'revers')),
    ('Vaselina', 'Gol', ('tir', 'but', 'lob')),
    ('Tiro (vaselina) - Parado', '', ('tir', 'arret', 'lob')),
    ('Pallonetto', 'Rete', ('tir', 'but', 'lob')),
    ('Gol de vaselina', '', ('tir', 'but', 'lob')),
    ('Gol (vaselina)', '', ('tir', 'but', 'lob')),
    ('Rete di rovescio', '', ('tir', 'but', 'revers')),
    ('Gol de revés', '', ('tir', 'but', 'revers')),
])
def test_es_it_technique(label, issue, expected):
    assert _read(label, issue) == ([expected], [])


def test_technique_without_outcome_still_refused():
    rows, errors = _read('Tiro de revés')
    assert rows == [] and 'sans issue' in errors[0]


def test_plain_goal_unchanged():
    assert _read('Gol')[0] == [('tir', 'but', '')]
    assert _read('Rete')[0] == [('tir', 'but', '')]
