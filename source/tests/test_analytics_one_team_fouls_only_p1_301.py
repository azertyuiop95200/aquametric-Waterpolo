"""P1-301 : codage d'une seule équipe où l'adversaire n'apparaît que par ses fautes commises (exclusions obtenues par
l'équipe codée) / temps morts : l'adversaire était compté « codé » -> « 1 – 0 », « 0 tir », « jamais en tête »."""
from analytics import events as ev
from analytics.cli import generate_report
from analytics.stats_export import teams_csv

HEAD = "periode,chrono,equipe,joueur,type,issue,situation,joueur2\n"


def _csv(extra_b):
    lines = []
    for p in (1, 2, 3, 4):
        lines += [f"{p},7:00,A,5,possession,but,,", f"{p},6:50,A,5,tir,but,,3", f"{p},5:00,A,4,possession,tir_rate,,",
                  f"{p},4:50,A,4,tir,arret,,", f"{p},3:00,A,6,possession,perte,,", f"{p},2:50,A,6,perte,,,"]
    return HEAD + '\n'.join(lines) + '\n' + extra_b


def test_opponent_with_only_fouls_is_uncoded():
    text = _csv("2,4:00,B,2,exclusion,,,7\n3,1:00,B,,temps_mort,,,\n")
    rows, errors = ev.load_events(text)
    assert not errors
    S = ev.compute(rows)
    assert S['equipes_non_codees'] == ['B'] and S['equipes_non_codees_fautes'] == ['B']
    html, _ = generate_report(text, team_names=('Lyon', 'Nice'))
    assert '<span class="num">4 – ?</span>' in html  # avant : « 4 – 0 »
    assert 'jamais en tête' not in html and 'id="equipeNonCodee"' in html
    assert 'seules les fautes / temps morts de Nice le sont' in html
    team = {r.split(',')[0]: r.split(',')[1:] for r in teams_csv(S).strip().split('\n')}
    assert team['Buts'][1] == '' and team['Tirs'][1] == ''


def test_opponent_with_a_shot_stays_coded():
    text = _csv("2,4:00,B,2,exclusion,,,7\n3,1:00,B,9,tir,hors_cadre,,\n")
    rows, _ = ev.load_events(text)
    S = ev.compute(rows)
    assert S['equipes_non_codees'] == [] and S['equipes_non_codees_fautes'] == []


def test_short_extract_not_flagged():
    rows, _ = ev.load_events(HEAD + "1,7:00,A,5,tir,but,,\n1,6:00,B,2,exclusion,,,5\n")
    assert ev.compute(rows)['equipes_non_codees'] == []


def test_app_summary_same_rule():
    from analytics.app_bridge import coding_summary
    out = coding_summary(_csv("2,4:00,B,2,exclusion,,,7\n"), names={'A': 'Lyon', 'B': 'Nice'})
    assert out['uncoded_teams'] == ['B']
    assert out['score']['B'] is None and out['score']['A'] == 4


def test_p2_210_fouls_committed_still_shown():
    import re
    text = _csv("2,4:00,B,2,exclusion,,,7\n3,3:00,B,4,exclusion,,,5\n")
    rows, _ = ev.load_events(text)
    S = ev.compute(rows)
    html, _ = generate_report(text, team_names=('Lyon', 'Nice'))
    m = re.search(r'<tr><td>Exclusions commises</td><td>(.*?)</td><td>(.*?)</td></tr>', html)
    assert m.group(2) == '2'  # avant : « – »
    m = re.search(r'<tr><td>Contres</td><td>(.*?)</td><td>(.*?)</td></tr>', html)
    assert m.group(2) == '–'
    team = {r.split(',')[0]: r.split(',')[1:] for r in teams_csv(S).strip().split('\n')}
    assert team['Exclusions commises'][1] == '2' and team['Buts'][1] == ''
