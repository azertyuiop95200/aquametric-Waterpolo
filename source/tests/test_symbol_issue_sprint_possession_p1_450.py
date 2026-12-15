"""P1-450 : issue en symbole (« ✗ », « ❌ », « ✓ ») sur un sprint / une possession vidée sans le dire : un sprint PERDU
(« ✗ ») était compté GAGNÉ par l'équipe de la ligne. Maintenant refusé avec la raison (jamais traduit)."""
import pytest

from analytics.app_bridge import merge_csv_files


def _import(kind, issue):
    text, _, errors, _ = merge_csv_files([('x.csv', f'periode;chrono;equipe;joueur;type;issue\n1;8:00;A;7;{kind};{issue}\n')])
    return text.strip().splitlines()[1:], errors


@pytest.mark.parametrize('kind', ['sprint', 'possession'])
@pytest.mark.parametrize('symbol', ['✗', '❌', '✓', '✔'])
def test_symbol_issue_rejected_with_reason(kind, symbol):
    rows, errors = _import(kind, symbol)
    assert rows == [] and len(errors) == 1 and 'symbole' in errors[0]


@pytest.mark.parametrize('issue,team', [('', 'A'), ('-', 'A'), ('Lost', 'B'), ('Won', 'A')])
def test_sprint_words_and_placeholders_unchanged(issue, team):
    rows, errors = _import('sprint', issue)
    assert not errors and rows[0].split(',')[2] == team


def test_symbol_on_exclusion_still_accepted():
    rows, errors = _import('exclusion', '✓')
    assert not errors and len(rows) == 1
