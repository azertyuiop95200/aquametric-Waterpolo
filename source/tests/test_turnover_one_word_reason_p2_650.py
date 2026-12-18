"""P2-650 : perte + raison d'UN mot dans la case type (« Turnover - Contrafault », « Turnover - Steal »,
« 30 sec violation ») : la raison va dans la note, sans faux avertissement « issue non utilisée … colonne décalée ? » ;
« Turnover - Lost Ball » (raison = l'action) : issue vidée. Un mot seul dans la COLONNE issue reste signalé (P2-477)."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    conflicts = []
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=conflicts)
    return rows, errors, conflicts


def test_one_word_reason_from_type_cell_goes_to_note_without_warning():
    rows, errors, conflicts = _merge("1,7:00,A,5,Turnover - Contrafault,,\n1,6:00,A,5,30 sec violation,,\n"
                                     "1,5:00,B,5,Turnover - Steal,,\n1,4:00,B,5,Turnover - Lost Ball,,\n")
    assert errors == []
    assert [(r['type'], r['issue'], r['note']) for r in rows] == [
        ('perte', '', 'raison : contrafault'), ('perte', '', 'raison : violation'), ('perte', '', 'raison : steal'),
        ('perte', '', '')]
    assert not any('issue non utilisée' in c for c in conflicts)
    assert all(not k.startswith('_raison') for r in rows for k in r)


def test_one_word_issue_column_still_flagged():
    rows, errors, conflicts = _merge("1,7:00,A,5,Perte,mauvaise,\n1,6:00,A,5,Exclusion,perte,\n")
    assert [(r['type'], r['issue']) for r in rows] == [('perte', 'mauvaise'), ('exclusion', 'perte')]
    assert any('issue non utilisée : 2 actions' in c for c in conflicts)
