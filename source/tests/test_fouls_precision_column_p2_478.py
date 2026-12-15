"""P2-478 : la liste « Exclusions et penalties » montre la précision codée (note « brutalité », raison écrite) et
l'exclusion pour le reste du match (3e faute personnelle) ; sans aucune précision, le tableau reste inchangé."""
import html as H

from analytics.app_bridge import merge_csv_files
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def _block(csv):
    html, _ = generate_report(csv)
    text = H.unescape(html)
    return text.split('id="listeExclusions"', 1)[1].split('</table>', 1)[0]


def test_note_and_third_foul_shown():
    csv = (HEAD + '1,7:00,B,4,exclusion,,,,,,,\n1,6:00,B,4,exclusion,,,,,,,\n'
           '2,5:00,B,4,penalty_concede,,,,,,,\n2,4:00,A,9,exclusion,,,,,,,brutalité — raison : coup de coude\n'
           '2,3:00,A,5,exclusion,,,,,,,\n')
    block = _block(csv)
    assert '<th>Précision codée</th>' in block
    assert 'exclue pour le reste du match (3e faute personnelle)' in block
    assert 'exclue pour le reste du match — brutalité — raison : coup de coude' in block
    # 1re et 2e fautes de la #4, exclusion simple de la #5 : rien d'inventé
    assert block.count('exclue pour le reste du match') == 2
    assert block.count('<td>–</td>') >= 3


def test_no_precision_keeps_table_unchanged():
    block = _block(HEAD + '1,7:00,B,4,exclusion,,,,,,,\n1,6:50,A,6,tir,but,superiorite,,,,,\n')
    assert 'Précision codée' not in block and 'reste du match' not in block


def test_reason_from_import_reaches_fouls_list():
    text, parsed, errors, _ = merge_csv_files(
        [("m.csv", "periode,chrono,equipe,joueur,type,issue\n1,07:00,B,9,exclusion,tenue du bras\n")], conflicts=[])
    assert not errors
    assert 'raison : tenue du bras' in _block(text)
