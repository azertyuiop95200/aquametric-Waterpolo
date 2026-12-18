"""P2-660 : complément entre parenthèses qui forme, sans elles, un type déjà connu (« Sprint (Won) », « Sprint (Lost) »,
« Steal (Ball) », « Exclusion (Drawn) », « Penalty (Drawn) ») : avant « type inconnu 'sprint_(won)' ». Les parenthèses
de situation (P2-95) ne changent pas."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=[])
    return rows, errors


def test_bracketed_known_types():
    rows, errors = _merge("1,8:00,A,5,Sprint (Won),,\n1,7:00,A,6,Sprint (Lost),,\n1,6:00,A,7,Steal (Ball),,\n"
                          "1,5:00,A,8,Exclusion (Drawn),,\n1,4:00,A,9,Penalty (Drawn),,\n")
    assert errors == []
    assert [(r['equipe'], r['joueur'], r['joueur2'], r['type']) for r in rows] == [
        ('A', '5', '', 'sprint'), ('B', '', '', 'sprint'), ('A', '7', '', 'interception'),
        ('B', '', '8', 'exclusion'), ('B', '', '9', 'penalty_concede')]


def test_situation_brackets_unchanged():
    rows, errors = _merge("1,7:00,A,5,Goal (6x5),,\n1,6:00,A,5,Exclusion (power play),,\n")
    assert errors == []
    assert [(r['type'], r['issue'], r['situation']) for r in rows] == [
        ('tir', 'but', 'superiorite'), ('exclusion', '', 'superiorite')]


def test_turnover_reason_in_brackets_is_kept():
    rows, errors = _merge("1,7:00,A,5,Turnover (30s),,\n1,6:00,A,5,Perte (30 s),,\n")
    assert errors == []
    assert [(r['type'], r['issue'], r['note']) for r in rows] == [('perte', 'fin_30s', ''), ('perte', 'fin_30s', '')]  # P2-661 : même lecture
