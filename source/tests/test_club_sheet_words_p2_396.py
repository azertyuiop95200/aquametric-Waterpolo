"""P2-396 : écritures de feuilles de club françaises encore refusées « type inconnu » : « Faute grave », « Faute de 20s »,
« Exclusion 20" », « Nage gagnée / perdue », « Mauvaise passe », « Tir au-dessus », « Transversale », « Tir capté »,
« But CA », « Tir CA », « Tir lob », « Tir dévié », « Mise en jeu », « Tir raté » (issue exigée). Les écritures ambiguës
(« Tir sauvé », « Tir raté » sans issue ou marqué) restent refusées, jamais devinées."""
from analytics.app_bridge import merge_csv_files

H = 'Periode,Chrono,Equipe,Bonnet,Action,Issue\n'


def _one(action, issue=''):
    text, _, errors, _ = merge_csv_files([('f.csv', H + f'1,7:00,A,5,{action},{issue}\n')])
    return [line.split(',')[2:7] + line.split(',')[11:12] for line in text.strip().splitlines()[1:]], errors


def test_unambiguous_club_words_are_read():
    cases = {
        ('Faute grave', ''): ['A', '5', 'exclusion', '', ''],
        ('Faute de 20s', ''): ['A', '5', 'exclusion', '', ''],
        ('Exclusion 20"', ''): ['A', '5', 'exclusion', '', ''],
        ('Nage gagnée', ''): ['A', '5', 'sprint', '', ''],
        ('Mauvaise passe', ''): ['A', '5', 'perte', '', ''],
        ('Passe ratée', ''): ['A', '5', 'perte', '', ''],
        ('Tir au-dessus', ''): ['A', '5', 'tir', 'hors_cadre', ''],
        ('Transversale', ''): ['A', '5', 'tir', 'poteau', ''],
        ('Tir capté', ''): ['A', '5', 'tir', 'arret', ''],
        ('But CA', ''): ['A', '5', 'tir', 'but', 'contre_attaque'],
        ('Tir CA', 'arrêt'): ['A', '5', 'tir', 'arret', 'contre_attaque'],
        ('CA', 'but'): ['A', '5', 'tir', 'but', 'contre_attaque'],
        ('Tir raté', 'arrêt'): ['A', '5', 'tir', 'arret', ''],
        ('Tir manqué', 'poteau'): ['A', '5', 'tir', 'poteau', ''],
    }
    for (action, issue), expected in cases.items():
        rows, errors = _one(action, issue)
        assert not errors, (action, errors)
        assert [r[:5] for r in rows] == [expected], action


def test_lost_swim_goes_to_other_team():
    rows, errors = _one('Nage perdue')
    assert not errors and rows[0][:5] == ['B', '', 'sprint', '', '']


def test_technique_kept_in_note():
    assert _one('Tir lob', 'but')[0][0][5] == 'lob'
    assert _one('Tir dévié', 'but')[0][0][5] == 'tir dévié'


def test_ambiguous_still_refused_with_reason():
    for action, issue in [('Tir raté', ''), ('Tir raté', 'but'), ('Tir dévié', ''), ('Tir CA', ''), ('Mise en jeu', '')]:
        rows, errors = _one(action, issue)
        assert not rows and errors and 'type inconnu' not in errors[0], (action, errors)
    rows, errors = _one('Tir sauvé')
    # P2-666 : toujours refusé, désormais AVEC la raison (avant : « type inconnu 'tir_sauve' »).
    assert not rows and 'type inconnu' not in errors[0] and "« sauve » ambiguë (arrêté par la gardienne ou contré ?)" in errors[0]


def test_shot_issue_words():
    for issue, expected in [('Capté', 'arret'), ('GB', 'arret'), ('Arrêt GB', 'arret'), ('Gardienne', 'arret'),
                            ('Pas cadré', 'hors_cadre'), ('Bloqué par défense', 'contre'), ('Contre défenseur', 'contre')]:
        rows, errors = _one('Tir', issue)
        assert not errors and rows[0][3] == expected, (issue, errors)
    for issue in ('Repoussé', 'Dévié'):
        rows, errors = _one('Tir', issue)
        assert not rows and 'ambiguë' in errors[0], (issue, errors)


def test_period_in_dashed_file_name():
    from analytics.app_bridge import period_from_name
    assert period_from_name('match - 3e periode.csv') == '3'
    assert period_from_name('Nice - Lyon - Q2.csv') == '2'
    assert period_from_name('x.xlsx › Nice - 4e quart temps') == '4'
    for name in ('U17 - 2.csv', 'Q1 - Q2.csv', 'Nice-Lyon Q1.csv', 'match - Feuil1', 'match_q2.csv', '2.csv'):
        assert period_from_name(name) is None, name


def test_dashed_period_files_merged():
    head = 'Chrono,Equipe,Bonnet,Action,Issue\n'
    text, _, errors, _ = merge_csv_files([('match - 1re periode.csv', head + '7:00,A,5,tir,but\n'),
                                          ('match - 2e periode.csv', head + '6:00,B,4,tir,but\n')])
    assert not errors
    assert [line.split(',')[0] for line in text.strip().splitlines()[1:]] == ['1', '2']
