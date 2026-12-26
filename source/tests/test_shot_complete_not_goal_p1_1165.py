"""P1-1165 : tir d'issue « Complete » (mot de PASSE : colonne décalée, tir cadré ?) : avant, compté BUT (but inventé au
score). Refusé avec l'issue écrite ; « Successful » / « Réussi » sur un tir restent des buts, « Complete » sur une passe reste réussie."""
import pytest

from analytics.app_bridge import merge_csv_files


def _rows(event, result):
    csv = f'Period,Clock,Team,Event,Result,Player\n1,7:00,A,{event},{result},5\n'.encode()
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    return [(r['type'], r['issue']) for r in rows], errors


@pytest.mark.parametrize('result', ['Complete', 'Complete!', 'complete'])
def test_shot_complete_refused(result):
    rows, errors = _rows('Shot', result)
    assert not rows and len(errors) == 1 and 'complete' in errors[0]


@pytest.mark.parametrize('result', ['Successful', 'Réussi', 'Goal'])
def test_shot_success_still_goal(result):
    assert _rows('Shot', result) == ([('tir', 'but')], [])


def test_pass_complete_unchanged():
    assert _rows('Pass', 'Complete') == ([('passe', 'reussie')], [])
