"""P2-44 : arrêts par gardienne et par zone de tir (tirs cadrés localisés, hors penalty)."""
from analytics.cli import generate_report
from analytics.events import compute, load_events

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,gardienne\n'
BODY = ('1,7:00,A,4,tir,arret,,3,10,1\n'      # 2-5 m axe, arrêt de B#1
        '1,6:00,A,5,tir,but,,3,10.5,1\n'      # 2-5 m axe, but
        '1,5:00,A,6,tir,arret,,10,10,1\n'     # +8 m, arrêt
        '1,4:00,A,7,tir,but,penalty,5,10,1\n'  # penalty : exclu des zones
        '1,3:00,A,8,tir,arret,,,,1\n'         # non localisé : exclu
        '1,2:00,A,9,tir,hors_cadre,,4,10,\n')      # non cadré : exclu


def test_zones_by_goalkeeper():
    rows, err = load_events(HEAD + BODY)
    assert not err
    S = compute(rows)
    z = S['gardiennes_zone'][('B', '1')]
    assert z == {'2-5 m axe': {'cadres': 2, 'arrets': 1}, '+8 m': {'cadres': 1, 'arrets': 1}}


def test_report_table_only_when_localised():
    html, _ = generate_report(HEAD + BODY)
    assert 'id="gardiennesZone"' in html and '<td>1/2</td>' in html
    html2, _ = generate_report(HEAD + '1,7:00,A,4,tir,arret,,,,1\n')
    assert 'id="gardiennes"' in html2 and 'id="gardiennesZone"' not in html2
