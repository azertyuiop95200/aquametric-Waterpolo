"""P2-653 : perte de balle dont l'issue est « fin des 30 s » (« Turnover - shot clock », colonne issue « 30s ») : raison de la
perte, pas un faux avertissement « issue non utilisée … colonne décalée ? ». Les autres issues d'un mot restent signalées."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    conflicts = []
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=conflicts)
    return rows, errors, conflicts


def test_shot_clock_turnover_not_flagged():
    rows, errors, conflicts = _merge("1,7:00,A,4,Turnover - shot clock,,\n1,6:00,B,2,Perte,30s,\n")
    assert errors == []
    assert [(r['type'], r['issue']) for r in rows] == [('perte', 'fin_30s'), ('perte', 'fin_30s')]
    assert not any('issue non utilisée' in c for c in conflicts)


def test_other_unused_issue_still_flagged():
    rows, errors, conflicts = _merge("1,7:00,A,4,Perte,30s,\n1,6:00,A,5,Exclusion,perte,\n")
    assert any('issue non utilisée : 1 action' in c and 'exclusion' in c for c in conflicts)
