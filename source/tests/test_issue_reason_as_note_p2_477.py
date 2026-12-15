"""P2-477 : raison écrite dans la colonne issue d'un type sans issue (perte « mauvaise passe ») -> reprise en note, plus
d'avertissement « issue non utilisée » ; un seul mot (colonne peut-être décalée) reste signalé."""
from analytics.app_bridge import merge_csv_files

CSV = ("periode,chrono,equipe,joueur,type,issue,note\n1,07:00,A,4,perte,mauvaise passe,\n"
       "1,06:00,A,3,perte,Ballon perdu (marcher),vu en vidéo\n1,05:00,A,4,exclusion,perte,\n"
       "1,04:00,B,7,interception,but,\n1,03:00,A,5,tir,but,\n")


def test_multi_word_reason_moves_to_note():
    conflicts = []
    text, parsed, errors, _ = merge_csv_files([("m.csv", CSV)], conflicts=conflicts)
    assert not errors
    pertes = [e for e in parsed if e['type'] == 'perte']
    assert len(pertes) == 2 and all(not e['issue'] for e in pertes)
    notes = sorted(e['note'] for e in pertes)
    assert notes == sorted(['vu en vidéo — raison : Ballon perdu (marcher)', 'raison : mauvaise passe'])
    flagged = [c for c in conflicts if c.startswith("issue non utilisée")]
    assert len(flagged) == 1 and "2 actions" in flagged[0]
    assert "mauvaise" not in flagged[0] and "exclusion « perte »" in flagged[0] and "interception « but »" in flagged[0]


def test_reason_alone_raises_no_warning_and_goal_count_unchanged():
    conflicts = []
    csv = "periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,perte,passe mal ajustée\n1,05:00,A,5,tir,but\n"
    _, parsed, errors, _ = merge_csv_files([("m.csv", csv)], conflicts=conflicts)
    assert not errors and not any(c.startswith("issue non utilisée") for c in conflicts), conflicts
    assert sum(e['type'] == 'tir' and e['issue'] == 'but' for e in parsed) == 1
    assert [e['note'] for e in parsed if e['type'] == 'perte'] == ['raison : passe mal ajustée']


def test_single_unknown_word_still_flagged():
    conflicts = []
    csv = "periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,perte,marcher\n"
    merge_csv_files([("m.csv", csv)], conflicts=conflicts)
    assert any(c.startswith("issue non utilisée") and "perte « marcher »" in c for c in conflicts), conflicts


def test_existing_brutality_note_stays_first():
    csv = "periode,chrono,equipe,joueur,type,issue,note\n1,07:00,A,4,exclusion,coup de coude,brutalité\n"
    _, parsed, errors, _ = merge_csv_files([("m.csv", csv)], conflicts=[])
    assert not errors
    note = [e['note'] for e in parsed if e['type'] == 'exclusion'][0]
    assert note.lower().startswith('brutalité') and 'raison : coup de coude' in note
