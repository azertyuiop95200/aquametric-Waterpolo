"""P1-154 : buts d'une situation comptés depuis les possessions « but » plafonnés par le score retenu (tirs « but »)."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _S(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return ev.compute(rows)


def test_possession_goal_without_goal_shot_never_exceeds_the_score():
    # Deux possessions 6c5 « but », un seul tir « but » (codé jeu placé) : 1 but marqué, donc 1 but en supériorité.
    S = _S('1,7:00,A,,possession,but,superiorite\n1,6:55,A,4,tir,but,\n'
           '1,5:00,A,,possession,but,superiorite\n'
           '1,4:00,B,,possession,but,contre_attaque\n')
    A, B = S['equipes']['A'], S['equipes']['B']
    assert A['buts'] == 1 and A['sup_buts'] == 1 and A['sup_occasions'] == 2
    assert A['par_periode'][1]['sup_buts'] == 1
    # B : possession de contre-attaque « but » sans aucun tir « but » -> 0 but (score des tirs), toujours 1 contre-attaque.
    assert B['buts'] == 0 and B['contre_attaques_buts'] == 0 and B['contre_attaques'] == 1
    assert B['transitions']['contre_attaques_buts'] == 0
    assert A['inf_buts_encaisses'] == 0
    # L'incohérence reste signalée, jamais masquée.
    assert any('par un but — le score retenu est celui des tirs' in c for c in S['coherence'])


def test_cap_is_per_period_and_keeps_possession_situation_goals():
    # P1-76 conservé : situation codée sur la seule possession, tir « but » sans situation -> compté en supériorité.
    # Mais le but de P2 sans tir « but » ne s'ajoute pas grâce au but de P1.
    S = _S('1,7:00,A,,possession,but,superiorite\n1,6:55,A,4,tir,but,\n'
           '2,7:00,A,,possession,but,superiorite\n')
    A = S['equipes']['A']
    assert A['sup_buts'] == 1
    assert [A['par_periode'][p]['sup_buts'] for p in (1, 2)] == [1, 0]


def test_goals_conceded_after_turnover_capped_by_opponent_goals():
    S = _S('1,7:00,A,,possession,perte,\n1,6:50,B,,possession,but,\n')
    assert S['equipes']['A']['transitions']['possessions_adverses_apres_perte'] == 1
    assert S['equipes']['A']['transitions']['buts_encaisses_apres_perte'] == 0
