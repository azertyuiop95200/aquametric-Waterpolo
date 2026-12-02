"""Supériorité / infériorité : jamais plus de buts que d'occasions (taux > 100 % ou défense négative)."""
from analytics.events import compute, load_events

CSV = """periode,chrono,equipe,joueur,type,issue,situation
1,7:00,A,5,exclusion,,
1,6:40,B,4,tir,but,superiorite
1,5:00,B,9,tir,but,superiorite
1,4:00,B,2,exclusion,,
1,3:40,A,7,tir,arret,superiorite
"""


def test_goals_in_superiority_imply_at_least_as_many_occasions():
    events, errors = load_events(CSV)
    assert not errors
    S = compute(events)
    B, A = S['equipes']['B'], S['equipes']['A']
    # Une seule exclusion de A codée, mais B marque deux fois en supériorité : 2 occasions au moins.
    assert B['sup_occasions'] == 2 and B['sup_buts'] == 2 and B['sup_pct'] == 100.0
    assert A['inf_occasions'] == 2 and A['inf_buts_encaisses'] == 2 and A['inf_pct_defendu'] == 0.0
    # Côté A : une exclusion de B, aucun but : 1 occasion, 0 %.
    assert A['sup_occasions'] == 1 and A['sup_pct'] == 0.0
    assert B['inf_pct_defendu'] == 100.0


def test_missing_exclusion_is_flagged_in_coherence_checks():
    events, _ = load_events(CSV)
    S = compute(events)
    assert any("2 but(s) en supériorité pour 1 supériorité(s) codée(s)" in i for i in S['coherence'])
    assert not any(i.startswith("Équipe A : ") and "supériorité codée" in i for i in S['coherence'])
