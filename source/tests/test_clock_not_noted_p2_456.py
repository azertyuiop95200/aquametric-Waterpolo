"""P2-456 : chrono « non relevé » écrit (« - », « --:-- », « ? », « n/a ») refusé avec un motif FAUX (« chrono '-' négatif »)
et case vide refusée « chrono invalide » sans dire quoi écrire. La ligne reste refusée (jamais de temps inventé)."""
import pytest

from analytics.app_bridge import merge_csv_files
from analytics.events import parse_clock


def _errors(clock):
    _, _, errors, _ = merge_csv_files([('x.csv', f'periode;chrono;equipe;joueur;type;issue\n1;{clock};A;7;tir;but\n'
                                                 '1;4:00;A;8;tir;but\n')])
    return errors


@pytest.mark.parametrize('clock', ['-', '—', '--:--', '?', '??:??', 'n/a', 'N/A', 'xx:xx', '–'])
def test_placeholder_clock_says_not_noted(clock):
    (error,) = _errors(clock)
    assert 'non relevé' in error and 'négatif' not in error


def test_empty_clock_says_missing():
    (error,) = _errors('')
    assert 'chrono manquant' in error and 'm:ss' in error


@pytest.mark.parametrize('clock', ['-1:00', '-0:10', '−0:05'])
def test_real_negative_clock_still_negative(clock):
    with pytest.raises(ValueError, match='négatif'):
        parse_clock(clock)


@pytest.mark.parametrize('clock,secs', [('7:30', 450), ('0:00', 0), ('7:30 restant', 450)])
def test_real_clock_unchanged(clock, secs):
    assert parse_clock(clock) == secs


@pytest.mark.parametrize('value', ['-', '?', 'n/a'])
def test_placeholder_elapsed_says_not_noted(value):
    _, _, errors, _ = merge_csv_files([('x.csv', f'periode;temps_ecoule;equipe;joueur;type;issue\n1;{value};A;7;tir;but\n')])
    assert len(errors) == 1 and 'non relevé' in errors[0] and 'illisible' not in errors[0]


def test_unreadable_elapsed_still_unreadable():
    _, _, errors, _ = merge_csv_files([('x.csv', 'periode;temps_ecoule;equipe;joueur;type;issue\n1;abc;A;7;tir;but\n')])
    assert len(errors) == 1 and 'illisible' in errors[0]


@pytest.mark.parametrize('value', ['', '-', '—'])
def test_missing_type_says_missing(value):
    _, _, errors, _ = merge_csv_files([('x.csv', f'periode;chrono;equipe;joueur;type;issue\n1;5:00;A;7;{value};but\n')])
    assert len(errors) == 1 and 'type manquant' in errors[0] and "''" not in errors[0]
