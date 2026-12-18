"""P2-667 : « Tir 6c5 - Raté » + issue « Arrêté » refusé « type inconnu » alors que « Tir - Raté » + « Arrêté » est lu
(P2-396) : tir arrêté, en supériorité. Un « raté » contredit par « But » reste refusé ; « Off » n'est pas un « raté »."""
import pytest

from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _read(label, issue=''):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + f"1,7:00,A,5,{label},{issue},\n").encode())],
                                         conflicts=[])
    return [(r['type'], r['issue'], r['situation']) for r in rows], errors


@pytest.mark.parametrize('label,issue,expected', [
    ('Tir 6c5 - Raté', 'Arrêté', ('tir', 'arret', 'superiorite')),
    ('Tir (6c5) raté', 'Hors cadre', ('tir', 'hors_cadre', 'superiorite')),
    ('Tir - Raté - CA', 'Poteau', ('tir', 'poteau', 'contre_attaque')),
    ('Shot - Missed or saved', 'Saved', ('tir', 'arret', 'jeu_place')),
])
def test_failed_shot_with_clear_issue(label, issue, expected):
    assert _read(label, issue) == ([expected], [])


@pytest.mark.parametrize('label,issue', [('Tir 6c5 - Raté', 'But'), ('Shot - Off', 'Blocked')])
def test_contradiction_or_non_failed_word_still_refused(label, issue):
    rows, errors = _read(label, issue)
    assert rows == [] and len(errors) == 1
