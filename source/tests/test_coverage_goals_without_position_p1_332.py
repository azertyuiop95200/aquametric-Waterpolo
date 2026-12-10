"""P1-332 (passage 180) : un match complet codé SANS position des tirs (x, y) affichait « Buts et score : Partiel »
alors que le score est juste ; la position ne sert qu'aux zones de tir. « Tirs, cadrage, conversion » reste partiel en
nommant ce qui manque."""
from analytics import advanced
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue\n'


def _rows(text):
    rows, errors = ev.load_events(HEAD + text)
    assert not errors, errors
    return {r['famille']: r for r in advanced.coverage(rows)}


def test_full_match_without_positions_has_measured_score():
    text = ''.join(f'{p},07:00,A,3,tir,but\n{p},05:00,B,4,tir,arret\n{p},04:00,A,5,tir,hors_cadre\n'
                   f'{p},03:00,B,6,tir,but\n' for p in (1, 2, 3, 4))
    st = _rows(text)
    assert st['Buts et score']['statut'] == 'Mesuré'
    shots = st['Tirs, cadrage, conversion']
    assert shots['statut'] == 'Partiel' and 'position des tirs (x, y)' in shots['prerequis']
    assert '16 sur 16 sans position' in shots['prerequis']


def test_goals_only_sheet_without_positions_still_partial_shots():
    st = _rows('1,7:00,A,3,tir,but\n1,6:00,B,5,tir,but\n')
    assert st['Buts et score']['statut'] == 'Mesuré'
    assert st['Tirs, cadrage, conversion']['statut'] == 'Partiel'


def test_one_team_coding_without_positions_score_still_partial():
    lines = ''.join(f"{1 + i // 6},{7 - i % 6}:00,A,{2 + i % 9},{'tir' if i % 3 else 'exclusion'},"
                    f"{('but', 'arret')[i % 2] if i % 3 else ''}\n" for i in range(24))
    st = _rows(lines)
    assert st['Buts et score']['statut'] == 'Partiel'   # l'adversaire n'est pas codé : score inconnu
