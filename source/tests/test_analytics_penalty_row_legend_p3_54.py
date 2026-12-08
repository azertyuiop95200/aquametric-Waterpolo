"""P3-54 : la légende du tableau « Exclusions et penalties » explique le « oui » d'une ligne penalty concédé."""
import html as H

from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def test_penalty_row_yes_is_explained_by_the_legend():
    csv = HEAD + '1,6:00,B,12,penalty_concede,,,,,4,,\n1,5:58,A,4,tir,but,penalty,,,,,\n'
    text = H.unescape(generate_report(csv)[0])
    row = text.split('id="listeExclusions"', 1)[1]
    assert 'Penalty concédé' in row and '<td>oui</td>' in row
    # Avant : la légende disait seulement « les buts sur penalty sont exclus », contredite par ce « oui ».
    assert 'pour un penalty concédé, tout but adverse de la fenêtre compte' in row
