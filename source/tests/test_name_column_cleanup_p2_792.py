"""P2-792 : colonne NOM à côté d'une colonne bonnet SÉPARÉE.

Feuille de totaux : « Dupont #7 » / « 7 Dupont » / « Dupont (7) » à côté du bonnet 7 = « Dupont » (avant : nom gardé tel
quel, autre que le « Dupont » de la feuille d'actions) ; « Dupont (9) » à côté du bonnet 7 = nom écarté + point à vérifier
(avant : bonnet 7 nommé sans mention). Les deux imports : marque de rôle (« Dupont (C) », « Dupont GK », « GK ») retirée."""
from analytics import box_score
from analytics.app_bridge import check_cap_name, merge_csv_files


def _box(cap, name):
    warnings = []
    rows, errors = box_score.parse_files([('b.csv', f"equipe,bonnet,nom,buts,tirs\nA,{cap},{name},2,5\n")], {},
                                         warnings=warnings)
    assert not errors
    return [(r['joueur'], r['nom']) for r in rows], warnings


def test_box_name_column_with_same_cap_is_the_name():
    for name in ('Dupont #7', '7 Dupont', 'Dupont (7)', 'Dupont n°7', 'Dupont (C)', 'Dupont GK', 'Dupont'):
        assert _box('7', name) == ([('7', 'Dupont')], []), name


def test_box_name_column_with_other_cap_is_flagged_not_kept():
    rows, warnings = _box('7', 'Dupont (9)')
    assert rows == [('7', '')]
    assert len(warnings) == 1 and 'bonnet 7' in warnings[0] and 'à vérifier' in warnings[0]


def test_role_mark_alone_is_not_a_name():
    assert _box('1', 'GK') == ([('1', '')], [])
    text = "periode,chrono,equipe,bonnet,nom,type,issue\n1,7:00,A,7,Dupont (C),tir,but\n1,6:00,A,1,GK,tir,arret\n"
    _, rows, errors, _ = merge_csv_files([('m.csv', text.encode())])
    assert not errors and [r['nom'] for r in rows] == ['Dupont', '']


def test_names_that_look_like_marks_are_kept():
    for name in ('Capucine', 'Gardi', 'Dupont C', 'Kim', 'Goal Marie'):
        assert check_cap_name('7', name) == (name, ''), name
