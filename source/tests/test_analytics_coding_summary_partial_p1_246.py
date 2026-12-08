"""P1-246 : résumé du codage (page résultat, rapport portable, contrôle du tableau) aligné sur le rapport complet :
codage d'une seule équipe -> buts / tirs de l'autre inconnus (jamais « 5 – 0 ») ; aucun tir codé -> score inconnu
(jamais « 0 – 0 ») ; dans les deux cas, aucun contrôle trompeur avec le score relu au tableau."""
from analytics.app_bridge import coding_summary, score_check

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _one_team_csv(n=24):
    lines, issues = [], ['but', 'arret', 'hors_cadre', 'contre']
    for i in range(n):
        p, sec = 1 + i // 6, 470 - (i % 6) * 70
        kind = ('tir', issues[i % 4]) if i % 3 else ('exclusion', '')
        lines.append(f"{p},{sec // 60}:{sec % 60:02d},A,{2 + i % 10},{kind[0]},{kind[1]},")
    return HEAD + '\n'.join(lines) + '\n'


def test_one_team_coding_leaves_other_team_unknown_and_skips_board_check():
    s = coding_summary(_one_team_csv())
    assert s['uncoded_teams'] == ['B'] and s['score_known'] is False
    assert s['score']['B'] is None and s['shots']['B'] is None
    assert s['score']['A'] == sum(1 for i in range(24) if i % 3 and i % 4 == 0)
    # Le tableau relu 4–9 ne doit pas être déclaré « en dessous » / « écart » d'un faux 4–0.
    assert score_check(s['score'], {'left': 4, 'right': 9, 'second': 1900}) is None


def test_fouls_only_sheet_has_unknown_score():
    text = HEAD + '1,07:00,A,3,exclusion,,\n1,06:00,B,5,exclusion,,\n2,05:00,A,4,exclusion,,\n'
    s = coding_summary(text)
    assert s['goals_known'] is False and s['score'] == {'A': None, 'B': None}
    assert s['uncoded_teams'] == []
    assert score_check(s['score'], {'left': 0, 'right': 0}) is None


def test_short_extract_and_full_coding_keep_numbers():
    s = coding_summary(HEAD + '1,07:00,A,3,tir,but,\n')  # extrait d'une ligne : pas « équipe non codée »
    assert s['uncoded_teams'] == [] and s['score'] == {'A': 1, 'B': 0} and s['score_known'] is True
    s = coding_summary(HEAD + '1,07:00,A,3,tir,but,\n1,06:00,B,5,tir,arret,\n')
    assert s['score'] == {'A': 1, 'B': 0} and s['shots'] == {'A': 1, 'B': 1}


def test_templates_render_question_marks_and_notice():
    import pathlib
    import jinja2
    root = pathlib.Path(__file__).resolve().parents[1] / 'templates'
    s = coding_summary(_one_team_csv())
    s['names'] = {'A': 'Lyon', 'B': 'Nice'}
    src = (root / 'analysis_report_portable.html').read_text(encoding='utf-8')
    line = next(l for l in src.splitlines() if 'id="codingSummary"' in l)
    html = jinja2.Environment().from_string(line).render(stats_summary=s)
    assert 'None' not in html and '– ?' in html and 'id="uncodedTeams"' in html and 'Nice : aucune action codée' in html


def test_scorers_sheet_has_unknown_shot_counts_but_known_score():
    s = coding_summary(HEAD + '1,07:00,A,3,tir,but,\n1,06:00,B,5,tir,but,\n2,05:00,A,4,tir,but,\n')
    assert s['score'] == {'A': 2, 'B': 1} and s['shots'] == {'A': None, 'B': None} and s['shots_known'] is False
