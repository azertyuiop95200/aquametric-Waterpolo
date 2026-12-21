"""P1-162 : passe décisive déduite de la passe réussie codée vers la buteuse juste avant le but."""
from analytics import events as ev
from analytics.cli import generate_report
from analytics.pool import Pool

HEAD = "periode,chrono,equipe,joueur,type,issue,situation,joueur2\n"


def _S(body):
    rows, errors = ev.load_events(HEAD + body)
    assert errors == []
    return rows, ev.compute(rows, Pool.for_category('femmes'), {'A': 'A', 'B': 'B'})


def test_pass_to_scorer_just_before_goal_is_the_assist():
    rows, S = _S("1,7:03,A,5,passe,reussie,,4\n1,7:00,A,4,tir,but,,\n")
    assert S['timeline'][0]['passeuse'] == '5' and S['timeline'][0]['passeuse_deduite'] is True
    assert S['equipes']['A']['passes_decisives'] == 1


def test_no_assist_when_pass_is_not_to_scorer_too_old_failed_or_interrupted():
    cases = ["1,7:03,A,5,passe,reussie,,6\n1,7:00,A,4,tir,but,,\n",            # receveuse ≠ buteuse
             "1,7:10,A,5,passe,reussie,,4\n1,7:00,A,4,tir,but,,\n",            # 10 s avant
             "1,7:03,A,5,passe,ratee,,4\n1,7:00,A,4,tir,but,,\n",              # passe ratée
             "1,7:04,A,5,passe,reussie,,4\n1,7:02,A,4,tir,arret,,\n1,7:00,A,4,tir,but,,\n",  # rebond entre les deux
             "1,7:03,A,5,passe,reussie,,4\n1,7:00,A,4,tir,but,penalty,\n",     # penalty
             "1,7:03,B,5,passe,reussie,,4\n1,7:00,A,4,tir,but,,\n"]            # autre équipe
    for body in cases:
        _rows, S = _S(body)
        assert S['timeline'][0]['passeuse'] == '', body


def test_typed_passer_is_never_replaced():
    _rows, S = _S("1,7:03,A,5,passe,reussie,,4\n1,7:00,A,4,tir,but,,9\n")
    assert S['timeline'][0]['passeuse'] == '9' and not S['timeline'][0]['passeuse_deduite']


def test_substitution_between_pass_and_goal_does_not_break_the_link():
    _rows, S = _S("1,7:03,A,5,passe,reussie,,4\n1,7:01,B,8,sortie,,,\n1,7:00,A,4,tir,but,,\n")
    assert S['timeline'][0]['passeuse'] == '5'


def test_report_marks_the_inferred_assist():
    html, errors = generate_report(HEAD + "1,7:03,A,5,passe,reussie,,4\n1,7:00,A,4,tir,but,,\n")
    assert errors == [] and '(passe codée)' in html
