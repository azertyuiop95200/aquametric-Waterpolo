"""P2-778 : colonne équipe « H » / « V » / « W » lue seulement avec le réglage « Notre équipe » ; « D » jamais lu."""
from analytics import app_bridge as ab

CSV = ("periode,chrono,equipe,bonnet,type,issue\n1,7:00,H,5,tir,but\n1,6:00,V,6,tir,arret\n"
       "1,5:00,W,7,tir,but\n1,4:00,D,8,tir,but")


def _import(venue):
    _, rows, errors, _ = ab.merge_csv_files([("m.csv", CSV.encode())], aliases=ab.team_aliases('Nice', 'Lyon', venue))
    return [(r['equipe'], r['joueur']) for r in rows], errors


def test_initials_need_our_team_setting():
    rows, errors = _import('')
    assert rows == [] and len(errors) == 4
    assert "domicile ou à l'extérieur" in errors[0] and "domicile ou à l'extérieur" in errors[1]
    assert "couleur de bonnet" in errors[2]


def test_home_visitor_initials_translated():
    assert _import('domicile')[0] == [('A', '5'), ('B', '6')]
    assert _import('exterieur')[0] == [('B', '5'), ('A', '6')]
    assert _import('blanc')[0] == [('A', '7')]


def test_d_never_read():
    for venue in ('domicile', 'fonce'):
        _, errors = _import(venue)
        assert any("équipe « D »" in e for e in errors)
