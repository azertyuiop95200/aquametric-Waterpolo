"""P2-333 : « zone la plus utilisée » ne cite plus une seule zone quand plusieurs comptent autant de tirs."""
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y\n'


def _report(rows):
    html, errors = generate_report(HEAD + rows, team_names=('Alpha', 'Beta'))
    assert errors == []
    return html


def test_zones_ex_aequo_toutes_citees():
    html = _report('1,7:30,A,5,tir,but,jeu_place,5,10\n'
                   '1,5:50,A,6,tir,but,jeu_place,1,9\n'
                   '1,3:00,B,7,tir,but,jeu_place,1,10\n')
    alpha = html.split('Alpha : ', 1)[1].split('.', 1)[0]
    assert 'zone la plus utilisée' not in alpha
    assert 'zones les plus utilisées, à égalité : 0-2 m et 2-5 m axe (1 tir chacune)' in alpha
    # Beta n'a qu'une zone : formulation inchangée.
    assert 'zone la plus utilisée : 0-2 m (1 tir)' in html


def test_zone_unique_inchangee():
    html = _report('1,7:30,A,5,tir,but,jeu_place,1,10\n'
                   '1,5:50,A,6,tir,arret,jeu_place,1,9\n'
                   '1,4:50,A,6,tir,but,jeu_place,4,10\n'
                   '1,3:00,B,7,tir,but,jeu_place,1,10\n')
    assert 'zone la plus utilisée : 0-2 m (2 tirs)' in html
    assert 'zones les plus utilisées' not in html


def test_p2_334_entete_liaisons_au_pluriel():
    head = 'periode,chrono,equipe,joueur,type,issue,joueur2\n'
    one, _ = generate_report(head + '1,7:00,A,5,passe,reussie,3\n1,6:00,A,3,tir,but,\n')
    assert 'Liaison la plus utilisée' in one and 'Liaisons les plus utilisées' not in one
    two, _ = generate_report(head + '1,7:00,A,5,passe,reussie,3\n1,6:50,A,3,passe,reussie,8\n1,6:00,A,8,tir,but,\n')
    assert 'Liaisons les plus utilisées' in two and 'Liaison la plus utilisée' not in two
