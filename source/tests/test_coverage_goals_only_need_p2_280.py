"""P2-280 (passage 180) : tirs sans position (famille déjà « Partiel ») + une équipe codée par ses seuls buts, ou feuille
de buteuses : la colonne « Pour compléter » ne parlait que de la position des tirs et taisait les tirs manqués inconnus."""
from analytics import advanced
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue\n'


def _rows(text):
    rows, errors = ev.load_events(HEAD + text)
    assert not errors, errors
    return {r['famille']: r for r in advanced.coverage(rows)}


def test_one_team_goals_only_without_positions_names_missed_shots():
    st = _rows(''.join(f'{p},07:00,A,3,tir,but\n{p},05:00,B,4,tir,arret\n{p},04:30,B,4,tir,but\n{p},04:00,A,5,tir,but\n'
                       for p in (1, 2, 3, 4)))
    shots = st['Tirs, cadrage, conversion']
    assert shots['statut'] == 'Partiel'
    assert "Tirs manqués des deux équipes" in shots['prerequis'] and 'position des tirs' in shots['prerequis']
    gk = st['Gardiennes, arrêts, relances']
    assert gk['statut'] == 'Partiel' and "arrêts face à l'équipe dont seuls les buts sont codés" in gk['prerequis']


def test_scorers_sheet_without_positions_names_missed_shots():
    st = _rows('1,7:00,A,3,tir,but\n1,6:00,B,5,tir,but\n')
    shots = st['Tirs, cadrage, conversion']
    assert shots['statut'] == 'Partiel' and shots['prerequis'].startswith('Tirs manqués (arrêt, hors cadre')
    assert st['Gardiennes, arrêts, relances']['statut'] == 'Non mesuré'
