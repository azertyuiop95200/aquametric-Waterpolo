"""P3-451 : issue écrite sur un type dont l'issue n'est lue par aucune statistique (exclusion « perte », interception « but »…) :
l'action reste comptée, mais l'import le signale au lieu de passer en silence."""
from analytics.app_bridge import merge_csv_files

CSV = ("periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,exclusion,perte\n1,06:00,B,7,interception,but\n"
       "1,05:00,A,5,tir,but\n1,04:00,A,5,exclusion,\n")


def test_issue_on_type_without_issue_is_flagged_but_kept():
    conflicts = []
    text, parsed, errors, _ = merge_csv_files([("match.csv", CSV)], conflicts=conflicts)
    assert not errors
    assert sum(e['type'] == 'exclusion' for e in parsed) == 2 and sum(e['type'] == 'interception' for e in parsed) == 1
    notes = [c for c in conflicts if c.startswith("issue non utilisée")]
    assert len(notes) == 1, conflicts
    assert "2 actions" in notes[0] and "exclusion « perte »" in notes[0] and "interception « but »" in notes[0]
    assert "match.csv, ligne 2" in notes[0]


def test_valid_issues_raise_no_warning():
    conflicts = []
    csv = ("periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,arret\n1,06:30,A,,possession,perte\n"
           "1,06:00,B,7,passe,reussie\n1,05:00,A,4,exclusion,\n1,04:00,B,3,contre,reussie\n1,03:00,A,2,faute,ordinaire\n")
    merge_csv_files([("m.csv", csv)], conflicts=conflicts)
    assert not any(c.startswith("issue non utilisée") for c in conflicts), conflicts
