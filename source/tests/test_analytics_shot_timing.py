"""P2-36 : moment du tir dans la possession (tranches 0-10 / 10-20 / 20+ s, tirs non rattachés)."""
from analytics import events as ev
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _S(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return ev.compute(rows)


def test_bands_and_unlinked_shots():
    S = _S('1,8:00,A,,possession,but,\n1,7:55,A,4,tir,but,\n'      # 5 s
           '1,7:00,A,,possession,tir_rate,\n1,6:35,A,5,tir,arret,\n'  # 25 s
           '1,6:00,B,,possession,perte,\n'
           '1,4:00,A,6,tir,hors_cadre,\n'                             # 180 s après la dernière possession A : non rattaché
           '2,7:50,A,7,tir,but,\n'                                    # aucune possession A en P2 : non rattaché
           '2,7:00,A,,possession,but,\n2,6:50,A,8,tir,but,penalty\n')  # penalty exclu
    m = S['equipes']['A']['moment_tir']
    assert m['tranches']['0-10 s'] == dict(tirs=1, buts=1, pct=100.0)
    assert m['tranches']['20 s et plus']['tirs'] == 1 and m['tranches']['10-20 s']['tirs'] == 0
    assert m['non_rattaches'] == 2
    assert S['equipes']['B']['moment_tir']['non_rattaches'] == 0


def test_no_possession_coded_means_not_measured():
    S = _S('1,7:00,A,4,tir,but,\n')
    assert S['equipes']['A']['moment_tir'] is None
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but,\n')
    assert 'id="momentTir"' not in html


def test_report_shows_table():
    html, _ = generate_report(HEAD + '1,8:00,A,,possession,but,\n1,7:55,A,4,tir,but,\n')
    assert 'id="momentTir"' in html and '1/1 (100 %)' in html.split('id="momentTir"')[1]


def test_insight_on_late_shots_needs_enough_linked_shots():
    from analytics.report import insights
    body = ''.join(f'1,{7 - i}:59,A,,possession,tir_rate,\n1,{7 - i}:{"35" if i < 2 else "55"},A,4,tir,arret,\n' for i in range(6))
    text = ' '.join(insights(_S(body)))
    assert 'Équipe A prend 2/6 tirs rattachés à une possession après 20 s' in text
    assert 'après 20 s de possession' not in ' '.join(insights(_S(body.split('1,5:59')[0])))
