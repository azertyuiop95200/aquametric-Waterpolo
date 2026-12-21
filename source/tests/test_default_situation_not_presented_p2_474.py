"""P2-474 : match où AUCUNE situation de jeu n'est codée (colonne « situation » absente ou vide, hors penalties) :
« Jeu placé (6c6) » n'est que la valeur par défaut d'une cellule vide. Avant : infobulles du graphique du score et de
la carte des tirs « (Jeu placé (6c6)) », tableau par situation sans explication, contrôle de cohérence « N tirs
saisis « jeu placé » » alors que rien n'a été saisi."""
import re

from analytics.cli import generate_report
from analytics.consistency import checks
from analytics.events import load_events

NO_SIT = ('periode,chrono,equipe,joueur,type,issue,x,y\n'
          '1,7:00,B,4,exclusion,,,\n1,6:50,A,5,tir,but,3,10\n1,6:00,A,6,tir,arret,4,8\n2,5:00,B,9,tir,but,2,10\n')
WITH_SIT = ('periode,chrono,equipe,joueur,type,issue,x,y,situation\n'
            '1,7:00,B,4,exclusion,,,,\n1,6:50,A,5,tir,but,3,10,\n1,6:00,A,6,tir,arret,4,8,contre_attaque\n'
            '2,5:00,B,9,tir,but,2,10,\n')


def _titles(html):
    return re.findall(r'<title>(.*?)</title>', html)


def test_tooltips_do_not_claim_six_on_six_when_no_situation_coded():
    html, _ = generate_report(NO_SIT)
    tips = ' '.join(_titles(html))
    assert 'Jeu placé' not in tips and 'situation non codée' in tips
    assert 'id="situationsTirsParDefaut"' in html


def test_coded_situations_keep_their_labels():
    html, _ = generate_report(WITH_SIT)
    tips = ' '.join(_titles(html))
    assert 'Jeu placé (6c6)' in tips and 'Contre-attaque' in tips and 'situation non codée' not in tips
    assert 'id="situationsTirsParDefaut"' not in html


def test_consistency_wording_without_coded_situation():
    rows, errors = load_events(NO_SIT)
    assert not errors
    msgs = [m for m in checks(rows, names={'A': 'Nice', 'B': 'Lille'}) if 'supériorité probable' in m]
    assert len(msgs) == 1 and 'saisi' not in msgs[0] and 'sans situation codée' in msgs[0]
    rows, _ = load_events(WITH_SIT)
    msgs = [m for m in checks(rows, names={'A': 'Nice', 'B': 'Lille'}) if 'supériorité probable' in m]
    assert len(msgs) == 1 and 'tir saisi « jeu placé »' in msgs[0]


def test_goalkeeper_breakdown_without_coded_situation():
    body = ('periode,chrono,equipe,joueur,type,issue,gardienne\n'
            '1,7:00,A,4,tir,but,1\n1,6:00,A,5,tir,arret,1\n')
    html, _ = generate_report(body)
    part = html.split('id="gardiennes"')[1].split('</table>')[0]
    assert 'situation non codée 1/2' in part and 'Jeu placé' not in part
