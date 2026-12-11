"""P2-281 (passage 181) : une famille finalement « Non mesuré » ne garde plus de « — manque : … » hérité de l'étape
« Partiel » (ex. gardiennes d'une feuille de buteuses : « manque : relances » à côté de « Non mesuré »)."""
from analytics import advanced
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue\n'


def _rows(text):
    rows, errors = ev.load_events(HEAD + text)
    assert not errors, errors
    return {r['famille']: r for r in advanced.coverage(rows)}


def test_scorers_sheet_goalkeepers_unmeasured_without_missing_note():
    gk = _rows('1,7:00,A,3,tir,but\n1,6:00,B,5,tir,but\n')['Gardiennes, arrêts, relances']
    assert gk['statut'] == 'Non mesuré'
    assert gk['prerequis'] == 'Tirs arrêtés et relances'
    assert 'manque' not in gk['prerequis']


def test_no_unmeasured_family_mentions_missing():
    for text in ('1,7:00,A,3,tir,but\n1,6:00,B,5,tir,but\n',
                 '1,7:00,A,3,tir,arret\n1,6:00,B,5,tir,but\n1,5:00,A,3,perte,\n'):
        for row in _rows(text).values():
            if row['statut'] == 'Non mesuré':
                assert 'manque' not in row['prerequis'], row


def test_partial_family_still_names_missing():
    gk = _rows('1,7:00,A,3,tir,arret\n1,6:00,B,5,tir,but\n')['Gardiennes, arrêts, relances']
    assert gk['statut'] == 'Partiel' and 'manque : relances' in gk['prerequis']
