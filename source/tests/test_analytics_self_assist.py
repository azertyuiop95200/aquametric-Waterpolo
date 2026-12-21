"""P1-159 : passeuse identique à la tireuse (ou à la receveuse) jamais comptée comme passe décisive / reçue."""
from analytics import events as ev
from analytics.cli import generate_report
from analytics.consistency import checks
from analytics.pool import Pool

CSV = """periode,chrono,equipe,joueur,type,issue,situation,joueur2
1,7:00,A,7,tir,but,jeu_place,#7
1,6:00,A,5,tir,but,jeu_place,3
1,5:00,A,4,passe,reussie,,4
1,4:00,B,9,tir,arret,jeu_place,
"""


def _rows():
    rows, errors = ev.load_events(CSV)
    assert errors == []
    return rows


def test_self_assist_is_not_counted_but_the_goal_is():
    rows = _rows()
    S = ev.compute(rows, Pool.for_category('femmes'), {'A': 'A', 'B': 'B'})
    assert S['equipes']['A']['buts'] == 2
    assert S['equipes']['A']['passes_decisives'] == 1
    goals = [g for g in S['timeline']]
    assert [g['passeuse'] for g in goals] == ['', '3']


def test_self_pass_keeps_the_pass_without_receiver():
    rows = _rows()
    p = [e for e in rows if e['type'] == 'passe'][0]
    assert p['joueur2'] == '' and p['passeuse_identique'] == '4' and p['issue'] == 'reussie'


def test_consistency_still_flags_the_self_assist():
    msgs = [m for m in checks(_rows(), names={'A': 'Granville', 'B': 'Nice'}) if 'même joueuse' in m]
    assert len(msgs) == 1 and '2 tirs ou passes où la passeuse' in msgs[0] and 'non comptée' in msgs[0]


def test_report_goal_list_has_no_self_assist():
    html, errors = generate_report(CSV, team_names=('Granville', 'Nice'))
    assert errors == []
    assert 'non comptée' in html


def test_defensive_actions_sum_is_marked_partial_when_parts_are_not_coded():
    # P1-160 : seuls les contres (tirs « contre ») sont codés -> somme partielle annoncée.
    csv = CSV + "1,3:00,B,9,tir,contre,jeu_place,\n"
    html, _ = generate_report(csv, team_names=('Granville', 'Nice'))
    assert '(hors interceptions, duels : non codés)' in html


def test_defensive_actions_sum_is_plain_when_all_parts_are_coded():
    csv = CSV + "1,3:00,B,9,tir,contre,jeu_place,\n1,2:30,A,4,interception,,,\n1,2:00,A,5,duel,gagne,,\n"
    csv += "1,1:30,B,9,duel,perdu,,\n"  # P1-300 : duels codés pour les deux équipes (sinon ceux de B sont inconnus)
    html, _ = generate_report(csv, team_names=('Granville', 'Nice'))
    assert 'hors interceptions' not in html and 'hors duels' not in html
