"""P2-447 : situations « 6/5 », « 5/6 », « Even strength », « Full strength », « Direct free throw », « Numerical
advantage / inferiority » refusées « situation inconnue » alors que « 6-5 », « Even », « Free throw » sont lues."""
import pytest

from analytics.app_bridge import merge_csv_files


def _situation(value):
    text, _, errors, _ = merge_csv_files(
        [('x.csv', f'periode;chrono;equipe;joueur;type;issue;situation\n1;5:00;A;7;tir;but;{value}\n')])
    rows = text.strip().splitlines()[1:]
    return (rows[0].split(',')[6] if rows else None), errors


@pytest.mark.parametrize('raw,situation', [('6/5', 'superiorite'), ('5/6', 'inferiorite'), ('6 / 5', 'superiorite'),
                                           ('Even strength', 'jeu_place'), ('Full strength', 'jeu_place'),
                                           ('Direct free throw', 'coup_franc'), ('Numerical advantage', 'superiorite'),
                                           ('Numerical inferiority', 'inferiorite')])
def test_read(raw, situation):
    assert _situation(raw) == (situation, [])


@pytest.mark.parametrize('raw', ['Advantage', 'Set play', 'PP'])
def test_ambiguous_still_rejected(raw):
    situation, errors = _situation(raw)
    assert situation is None and errors
