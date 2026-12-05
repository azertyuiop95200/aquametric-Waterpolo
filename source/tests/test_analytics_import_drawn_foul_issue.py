"""P1-139 : faute dont l'issue dit « obtenue » = faute de l'AUTRE équipe (avant : comptée commise, inversée)."""
from analytics.app_bridge import merge_csv_files
from analytics.consistency import checks
from analytics.events import compute, load_events


def _merge(rows):
    text = "periode,chrono,equipe,joueur,type,issue,joueur2\n" + "\n".join(rows) + "\n"
    return merge_csv_files([("m.csv", text)])


def test_exclusion_with_drawn_issue_is_a_foul_of_the_other_team():
    _, parsed, errors, _ = _merge(["1,6:10,A,7,Exclusion,Drawn,", "2,3:00,B,4,Exclusion,Obtenue,",
                                   "3,1:00,A,9,Penalty conceded,Earned,", "4,5:00,A,2,Faute,Provoquée,"])
    assert not errors, errors
    got = sorted((e['periode'], e['equipe'], e['type'], e['joueur'], e['joueur2'], e['issue']) for e in parsed)
    assert got == [(1, 'B', 'exclusion', '', '7', ''), (2, 'A', 'exclusion', '', '4', ''),
                   (3, 'B', 'penalty_concede', '', '9', ''), (4, 'B', 'faute', '', '2', '')]
    S = compute(parsed)
    assert S['equipes']['A']['exclusions_obtenues'] == 1 and S['equipes']['A']['exclusions_commises'] == 1
    assert S['equipes']['A']['penalties_obtenus'] == 1 and S['equipes']['A']['penalties_concedes'] == 0
    assert S['joueuses'][('A', '7')]['excl_provoquees'] == 1


def test_committed_issue_is_cleared_and_kept_on_the_coded_team():
    _, parsed, errors, _ = _merge(["1,6:10,A,7,Exclusion,Committed,3"])
    assert not errors, errors
    assert [(e['equipe'], e['joueur'], e['joueur2'], e['issue']) for e in parsed] == [('A', '7', '3', '')]


def test_drawn_issue_with_a_provoker_is_rejected_not_guessed():
    _, parsed, errors, _ = _merge(["1,6:10,A,7,Exclusion,Drawn,3"])
    assert parsed == [] and len(errors) == 1 and 'fautive' in errors[0]


def test_legacy_stored_drawn_issue_is_flagged():
    rows, _ = load_events("periode,chrono,equipe,joueur,type,issue\n1,6:10,A,7,exclusion,drawn\n")
    assert any("issue « obtenue »" in m for m in checks(rows))
    rows, _ = load_events("periode,chrono,equipe,joueur,type,issue\n1,6:10,A,7,exclusion,\n")
    assert not any("issue « obtenue »" in m for m in checks(rows))


def test_english_export_words_p2_99():
    _, parsed, errors, _ = _merge(["1,6:10,A,7,Penalty won,,", "1,5:10,B,3,Ball lost,,", "1,4:10,A,5,Shot clock violation,,",
                                   "1,8:00,A,1,Sprint won,,", "2,8:00,A,4,Swim off lost,,", "1,3:00,B,8,Shot on goal,Saved by GK,"])
    assert not errors, errors
    got = sorted((e['periode'], e['chrono'], e['equipe'], e['type'], e['issue'], e['joueur'], e['joueur2']) for e in parsed)
    assert got == [(1, 180, 'B', 'tir', 'arret', '8', ''), (1, 250, 'A', 'perte', '', '5', ''),
                   (1, 310, 'B', 'perte', '', '3', ''), (1, 370, 'B', 'penalty_concede', '', '', '7'),
                   (1, 480, 'A', 'sprint', '', '1', ''), (2, 480, 'B', 'sprint', '', '', '')]
