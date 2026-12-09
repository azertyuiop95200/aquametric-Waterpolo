"""P1-304 : couverture des 12 familles alignée sur le rapport pour les codages d'une seule équipe — adversaire présent
seulement par ses fautes (P1-301) et types codés d'un seul côté (P1-298 / P1-299 / P1-300) : « ● Mesuré » s'affichait
au-dessus de valeurs « – »."""
from analytics import advanced
from analytics import events as ev
from tests.test_analytics_one_team_fouls_only_p1_301 import _csv

HEAD = "periode,chrono,equipe,joueur,type,issue,situation,joueur2\n"


def _status(text):
    rows, errors = ev.load_events(text)
    assert not errors
    return {r['famille'].split(',')[0]: r for r in advanced.coverage(rows)}


def test_opponent_with_only_fouls_makes_families_partial():
    cov = _status(_csv("2,4:00,B,2,exclusion,,,7\n3,1:00,B,,temps_mort,,,\n"))
    assert cov['Possessions']['statut'] == 'Partiel'
    assert cov['Fautes']['statut'] == 'Partiel'
    assert 'une seule équipe codée' in cov['Possessions']['prerequis']


def test_possessions_one_side_partial():
    cov = _status(_csv("2,4:00,B,2,tir,but,,\n2,3:00,B,3,possession,perte,,\n"))
    assert cov['Possessions']['statut'] == 'Mesuré'  # les deux équipes ont des possessions codées
    cov = _status(_csv("2,4:00,B,2,tir,but,,\n"))
    assert cov['Possessions']['statut'] == 'Partiel'
    assert 'codés pour une seule équipe' in cov['Possessions']['prerequis']


def test_passes_one_side_partial():
    base = HEAD + "1,7:00,A,5,passe,reussie,,6\n1,6:50,A,6,tir,but,,\n1,6:00,B,3,tir,arret,,\n"
    assert _status(base)['Passes']['statut'] == 'Partiel'
    assert _status(base + "1,5:00,B,3,passe,reussie,,4\n")['Passes']['statut'] == 'Mesuré'
