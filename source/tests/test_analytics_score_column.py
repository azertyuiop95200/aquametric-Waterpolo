"""Colonne « score » d'un export : contrôle des buts codés, jamais source du score (P1-53)."""
from analytics.app_bridge import merge_csv_files


def _conflicts(text, *more):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("m.csv", text), *more], conflicts=conflicts)
    return parsed, errors, [c for c in conflicts if c.startswith('colonne score')]


def test_consistent_score_column_gives_no_warning():
    text = ("periode,chrono,equipe,joueur,type,issue,score\n1,7:00,A,5,tir,but,1-0\n1,6:00,B,3,tir,but,1-1\n"
            "1,5:00,A,4,tir,arret,1-1\n2,7:00,B,2,faute,,1-1\n")
    parsed, errors, warn = _conflicts(text)
    assert len(parsed) == 4 and not errors and not warn


def test_missing_goal_is_flagged_and_score_not_changed():
    text = "periode,chrono,equipe,joueur,type,issue,score\n1,7:00,A,5,tir,but,1-0\n1,4:00,A,4,tir,but,3-0\n"
    parsed, _, warn = _conflicts(text)
    assert sum(1 for e in parsed if e['issue'] == 'but') == 2  # rien n'est ajouté
    assert len(warn) == 1 and '« 3-0 »' in warn[0] and '2-0' in warn[0] and 'P1 4:00' in warn[0]


def test_reversed_team_order_is_detected():
    text = ("periode,chrono,equipe,joueur,type,issue,score\n1,7:00,A,5,tir,but,0-1\n1,6:00,B,3,tir,but,1-1\n"
            "1,4:00,A,4,tir,but,1-2\n")
    assert not _conflicts(text)[2]


def test_score_checked_against_goals_of_all_files_and_shootout_ignored():
    p1 = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n"
    p2 = "periode,chrono,equipe,joueur,type,issue,score\n2,7:00,B,3,tir,but,1-1\nTAB,0:00,A,4,tir,but,9-9\n"
    assert not _conflicts(p1, ("p2.csv", p2))[2]


def test_unreadable_score_values_are_ignored():
    text = "periode,chrono,equipe,joueur,type,issue,score\n1,7:00,A,5,tir,but,un à zéro\n"
    assert not _conflicts(text)[2]
