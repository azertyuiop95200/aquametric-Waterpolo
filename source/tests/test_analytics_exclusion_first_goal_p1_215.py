"""P1-215 : « But adverse ≤ 20 s » d'une exclusion = le PREMIER but de la fenêtre, comme after_exclusions."""
from analytics import events as ev

HEAD = "periode,chrono,equipe,joueur,type,issue,situation,joueur2\n"


def _S(body):
    rows, errors = ev.load_events(HEAD + body)
    assert errors == []
    return ev.compute(rows)


def test_shorthanded_goal_ends_exclusion_before_opponent_goal():
    # A exclue à 7:00, A marque en infériorité à 6:55, B marque à 6:45 (après le retour de l'exclue).
    S = _S("1,7:00,A,3,exclusion,,,\n1,6:55,A,4,tir,but,,\n1,6:45,B,8,tir,but,,\n")
    assert S['fautes_graves'][0]['but_adverse_20s'] is False
    ae = S['apres_exclusion']['B']
    assert ae['suivies_but'] == 0 and ae['suivies_but_encaisse'] == 1


def test_opponent_goal_first_still_counts():
    S = _S("1,7:00,A,3,exclusion,,,\n1,6:50,B,8,tir,but,,\n1,6:45,A,4,tir,but,,\n")
    assert S['fautes_graves'][0]['but_adverse_20s'] is True
    assert S['apres_exclusion']['B']['suivies_but'] == 1


def test_penalty_concede_unchanged_and_sections_agree_on_random_cases():
    S = _S("1,7:00,A,3,penalty_concede,,,\n1,7:00,B,8,tir,but,penalty,\n")
    assert S['fautes_graves'][0]['but_adverse_20s'] is True
    import random
    rnd = random.Random(215)
    for _ in range(200):
        lines, t = [], 470
        for _ in range(rnd.randint(1, 8)):
            t -= rnd.randint(0, 15)
            if t < 0:
                break
            team = rnd.choice('AB')
            kind = rnd.choice(['exclusion', 'but', 'but'])
            ch = f"{t // 60}:{t % 60:02d}"
            lines.append(f"1,{ch},{team},3,exclusion,,,\n" if kind == 'exclusion' else f"1,{ch},{team},4,tir,but,,\n")
        S = _S(''.join(lines))
        if not S['apres_exclusion']:
            continue
        for T in 'AB':
            mine = [f for f in S['fautes_graves'] if f['type'] == 'exclusion' and f['equipe'] != T]
            assert sum(f['but_adverse_20s'] for f in mine) == S['apres_exclusion'][T]['suivies_but'], lines
