"""P2-279 (passage 180) : une famille « Partiel » de la couverture nomme ce qui manque (avant : exigence générique
« Tirs arrêtés et relances » alors que les arrêts étaient mesurés)."""
from analytics import advanced
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _rows(text):
    rows, errors = ev.load_events(HEAD + text)
    assert not errors, errors
    return {r['famille']: r for r in advanced.coverage(rows)}


def test_partial_families_name_the_missing_part():
    text = ''.join(f'{p},07:30,A,3,tir,but,\n{p},06:40,B,4,tir,arret,\n{p},06:00,B,9,faute,,\n'
                   f'{p},05:00,B,6,tir,but,\n{p},04:00,A,7,interception,,\n{p},03:00,A,2,perte,,\n' for p in (1, 2, 3, 4))
    st = _rows(text)
    gk = st['Gardiennes, arrêts, relances']
    assert gk['statut'] == 'Partiel' and 'manque : relances de la gardienne' in gk['prerequis']
    d = st['Défense, duels, pression']
    assert d['statut'] == 'Partiel' and 'manque : duels non codés' in d['prerequis'] and 'interceptions' not in d['prerequis'].split('manque')[1]
    f = st['Fautes, exclusions, penalties']
    assert f['statut'] == 'Partiel' and 'manque : aucune exclusion codée' in f['prerequis']
    poss = st['Possessions, pertes, durée']
    assert poss['statut'] == 'Partiel' and 'manque : lignes « possession »' in poss['prerequis']
    assert 'manque : position des tirs (x, y)' in st['Tirs, cadrage, conversion']['prerequis']


def test_measured_family_has_no_missing_text():
    text = ''.join(f'{p},07:30,A,3,tir,but,\n{p},07:00,A,3,tir,arret,\n{p},06:40,B,4,tir,arret,\n{p},05:00,A,1,relance,reussie,\n'
                   f'{p},04:00,B,1,relance,reussie,\n' for p in (1, 2, 3, 4))
    gk = _rows(text)['Gardiennes, arrêts, relances']
    assert gk['statut'] == 'Mesuré' and 'manque' not in gk['prerequis']
