"""P1-248 : colonne « score » d'un export comparée à un codage partiel : codage d'une seule équipe -> seule sa part du
score est contrôlée (« 5-3 » ne sort pas en écart pour les 3 buts adverses non codés) ; aucun tir codé -> aucun
contrôle. Un vrai but manquant de l'équipe codée reste signalé."""
from analytics.app_bridge import merge_csv_files

HEAD = 'periode,chrono,equipe,joueur,type,issue,score\n'


def _warn(text):
    conflicts = []
    merge_csv_files([("m.csv", text)], conflicts=conflicts)
    return [c for c in conflicts if c.startswith('colonne score')]


def _one_team(goal_lines_ok=True, n=24):
    lines, a = [], 0
    for i in range(n):
        p, sec = 1 + i // 6, 470 - (i % 6) * 70
        goal = i % 4 == 0
        a += goal
        shown = a if goal_lines_ok or i < 12 else a + 1  # au-delà de la 12e ligne : un but de A manque au codage
        lines.append(f"{p},{sec // 60}:{sec % 60:02d},A,{2 + i % 10},tir,{'but' if goal else 'arret'},{shown}-{i // 5}")
    return HEAD + '\n'.join(lines) + '\n'


def test_one_team_coding_checks_only_the_coded_team_part():
    assert _warn(_one_team()) == []


def test_missing_goal_of_coded_team_still_flagged_with_unknown_opponent():
    warn = _warn(_one_team(goal_lines_ok=False))
    assert warn and 'équipe B non codée' in warn[0] and '-?' in warn[0]


def test_no_shot_coded_means_no_score_check():
    text = HEAD + '1,7:00,A,5,exclusion,,1-0\n1,6:00,B,3,exclusion,,2-1\n'
    assert _warn(text) == []
