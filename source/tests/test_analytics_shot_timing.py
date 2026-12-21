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
    html, _ = generate_report(HEAD + '1,8:00,A,,possession,but,\n1,7:55,A,4,tir,but,\n1,6:00,B,5,tir,arret,\n')
    assert 'id="momentTir"' in html and '1/1 (100 %)' in html.split('id="momentTir"')[1]
    # P1-243 / P1-256 : un seul tir codé, « but » -> tirs manqués inconnus : « 1/– », jamais « 1/1 (100 %) ».
    html, _ = generate_report(HEAD + '1,8:00,A,,possession,but,\n1,7:55,A,4,tir,but,\n')
    sec = html.split('id="momentTir"')[1].split('</table>')[0]
    assert '1/–' in sec and '(100 %)' not in sec


def test_insight_on_late_shots_needs_enough_linked_shots():
    from analytics.report import insights
    body = ''.join(f'1,{7 - i}:59,A,,possession,tir_rate,\n1,{7 - i}:{"35" if i < 2 else "55"},A,4,tir,arret,\n' for i in range(6))
    text = ' '.join(insights(_S(body)))
    assert 'Équipe A prend 2/6 tirs rattachés à une possession après 20 s' in text
    assert 'après 20 s de possession' not in ' '.join(insights(_S(body.split('1,5:59')[0])))


def test_opponent_possession_in_between_unlinks_the_shot():
    """La possession du tir n'est pas codée (B a eu le ballon entre-temps) : le tir n'est pas mesuré depuis
    l'ancienne possession A (25 s, « 20 s et plus » à tort) mais compté « non rattaché »."""
    S = _S('1,8:00,A,,possession,perte,\n1,7:50,B,,possession,perte,\n1,7:35,A,4,tir,arret,\n')
    m = S['equipes']['A']['moment_tir']
    assert all(b['tirs'] == 0 for b in m['tranches'].values())
    assert m['non_rattaches'] == 1


def test_opponent_possession_starting_at_the_shot_instant_follows_the_shot():
    """Relance adverse codée à la même seconde que le tir : c'est la possession suivante, le tir reste rattaché."""
    S = _S('1,8:00,A,,possession,tir_rate,\n1,7:52,A,4,tir,arret,\n1,7:52,B,,possession,perte,\n')
    m = S['equipes']['A']['moment_tir']
    assert m['tranches']['0-10 s']['tirs'] == 1 and m['non_rattaches'] == 0


def test_late_shots_called_forced_only_when_less_successful_p1_167():
    """P1-167 : « tirs forcés » seulement si les tirs après 20 s réussissent moins que ceux pris avant."""
    from analytics.report import insights

    def body(late_issue, early_issue):
        return ''.join(f'1,{7 - i}:59,A,,possession,tir_rate,\n'
                       f'1,{7 - i}:{"35" if i < 2 else "55"},A,4,tir,{late_issue if i < 2 else early_issue},\n'
                       for i in range(6))
    text = ' '.join(insights(_S(body('but', 'arret'))))
    assert 'Équipe A prend 2/6 tirs' in text and 'pas de signe de tirs forcés' in text and 'souvent forcés' not in text
    text = ' '.join(insights(_S(body('arret', 'but'))))
    assert 'moins réussis que les tirs pris plus tôt (100 % avant 20 s)' in text
