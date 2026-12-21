"""P2-793 : joueuse désignée par son NOM seul avec marque de rôle (« Dupont (C) », « Martin GK », « Dupont* ») = même
joueuse que « Dupont » (avant : deux joueuses, buts / passes éclatés). « GK » seul, « Dupont C », « Capucine » inchangés."""
from analytics import box_score
from analytics.app_bridge import merge_csv_files, split_cap_name


def test_role_mark_after_name_only_is_removed():
    for raw, name in (('Dupont (C)', 'Dupont'), ('Martin GK', 'Martin'), ('Dupont*', 'Dupont'), ('Dupont (GK)', 'Dupont')):
        assert split_cap_name(raw) == (name, ''), raw
    for raw in ('GK', '(C)', 'Dupont C', 'Capucine', 'Kim'):
        assert split_cap_name(raw) == (raw, ''), raw


def test_events_by_name_with_mark_merge_into_one_player():
    text = ("periode,chrono,equipe,joueur,type,issue,passeuse\n"
            "1,7:00,A,Dupont (C),tir,but,Martin*\n1,6:00,A,Dupont,tir,but,Martin\n")
    _, rows, errors, _ = merge_csv_files([('m.csv', text.encode())])
    assert not errors
    assert {r['joueur'] for r in rows} == {'Dupont'} and {r['joueur2'] for r in rows} == {'Martin'}


def test_box_sheet_name_with_mark():
    rows, errors = box_score.parse_files([('b.csv', "equipe,joueur,buts,tirs\nA,Dupont (C),2,5\nA,Martin GK,0,0\n")], {})
    assert not errors and [(r['joueur'], r['nom']) for r in rows] == [('Dupont', 'Dupont'), ('Martin', 'Martin')]
