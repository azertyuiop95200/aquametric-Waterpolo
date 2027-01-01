"""P3-2611 (lacune 700) : points clés « Équipe A obtient 1 occasion de supériorité ; buts en supériorité non mesurés (aucun
tir ni possession codé « superiorite ») » puis, plus bas, « Exclusions adverses suivies d'un but dans les 20 s : Équipe A
1/1 » : les deux sont vrais mais se lisaient comme une contradiction — rapprochés dans la première ligne."""
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def test_sup_unknown_line_mentions_goal_after_exclusion():
    html, _ = generate_report(HEAD + '1,6:00,B,3,exclusion,,\n1,5:45,A,4,tir,but,\n')
    assert ("buts en supériorité non mesurés (aucun tir ni possession codé « superiorite »). D'après les chronos, 1/1 "
            "exclusion adverse suivie d'un but d'Équipe A dans les 20 s — sans preuve que le surnombre durait encore.") in html
    # ligne des exclusions suivies d'un but gardée
    assert "Exclusions adverses suivies d'un but dans les 20 s (hors penalty) : Équipe A 1/1." in html


def test_plural_and_no_goal():
    html, _ = generate_report(HEAD + '1,6:00,B,3,exclusion,,\n1,5:45,A,4,tir,but,\n2,6:00,B,3,exclusion,,\n'
                                     '2,5:00,A,4,tir,arret,\n')
    assert "D'après les chronos, 1/2 exclusions adverses suivies d'un but d'Équipe A dans les 20 s" in html
