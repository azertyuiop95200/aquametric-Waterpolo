"""P1-214 : passe vers la buteuse codée à la même seconde que le but mais rangée après lui = passe décisive."""
from analytics import events as ev

HEAD = "periode,chrono,equipe,joueur,type,issue,situation,joueur2\n"


def _S(body):
    rows, errors = ev.load_events(HEAD + body)
    assert errors == []
    return ev.compute(rows)


def test_pass_after_goal_row_same_second_is_the_assist():
    S = _S("1,7:00,A,4,tir,but,,\n1,7:00,A,5,passe,reussie,,4\n")
    assert S['timeline'][0]['passeuse'] == '5' and S['timeline'][0]['passeuse_deduite'] is True
    assert S['equipes']['A']['passes_decisives'] == 1


def test_pass_after_goal_with_substitution_between_still_counts():
    S = _S("1,7:00,A,4,tir,but,,\n1,7:00,A,9,entree,,,\n1,7:00,A,5,passe,reussie,,4\n")
    assert S['timeline'][0]['passeuse'] == '5'


def test_no_assist_from_later_pass_or_other_team_or_other_receiver():
    for body in ("1,7:00,A,4,tir,but,,\n1,6:59,A,5,passe,reussie,,4\n",       # passe plus tard : pas la décisive
                 "1,7:00,A,4,tir,but,,\n1,7:00,B,5,passe,reussie,,4\n",       # autre équipe (remise en jeu)
                 "1,7:00,A,4,tir,but,,\n1,7:00,A,5,passe,reussie,,6\n",       # vers une autre joueuse
                 "1,7:00,A,4,tir,but,,\n1,7:00,A,5,passe,ratee,,4\n"):        # passe ratée
        S = _S(body)
        assert S['timeline'][0]['passeuse'] == '', body


def test_coded_passer_never_replaced():
    S = _S("1,7:00,A,4,tir,but,,7\n1,7:00,A,5,passe,reussie,,4\n")
    assert S['timeline'][0]['passeuse'] == '7' and not S['timeline'][0]['passeuse_deduite']
