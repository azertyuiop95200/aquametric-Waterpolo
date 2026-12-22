"""P2-1164 : issues de passe « Unsuccessful », « Fail », « Failure », « Not completed », « Out », « Out of bounds », « Blocked » :
avant, passe rejetée « issue de passe : ratee ou reussie ». Sur un tir, les mots sans issue de tir précise restent refusés."""
import pytest

from analytics.app_bridge import merge_csv_files


def _rows(event, result):
    csv = f'Period,Clock,Team,Event,Result,Player\n1,7:00,A,{event},{result},5\n'.encode()
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    return [(r['type'], r['issue']) for r in rows], errors


@pytest.mark.parametrize('result', ['Unsuccessful', 'Fail', 'Failure', 'Not completed', 'Out', 'Out of bounds', 'Blocked'])
def test_failed_pass(result):
    assert _rows('Pass', result) == ([('passe', 'ratee')], [])


@pytest.mark.parametrize('result', ['Unsuccessful', 'Fail', 'Failure', 'Not completed'])
def test_shot_still_refused(result):
    rows, errors = _rows('Shot', result)
    assert not rows and errors


def test_shot_out_and_blocked_unchanged():
    assert _rows('Shot', 'Out') == ([('tir', 'hors_cadre')], [])
    assert _rows('Shot', 'Blocked') == ([('tir', 'contre')], [])
