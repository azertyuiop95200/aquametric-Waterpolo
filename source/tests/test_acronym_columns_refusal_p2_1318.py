"""P2-1318 : colonnes « LUC ; GWP » (une par équipe) pour un match saisi avec des noms COURTS : le refus disait « fichier d'une seule
équipe : choisir à l'import l'équipe de ces fichiers » (faux, et la question d'équipe était posée). Il dit désormais pourquoi ces
colonnes ne sont pas lues ; rien n'est deviné."""
from analytics.app_bridge import TEAM_QUESTION_MARKERS, import_questions, merge_csv_files, team_aliases

SHORT = team_aliases('Lille', 'Granville')
TEXT = 'periode;chrono;LUC;GWP;action;resultat\n1;7:30;7;;tir;but\n'


def test_refusal_explains_acronym_columns():
    _, parsed, errors, _ = merge_csv_files([('m.csv', TEXT.encode())], aliases=SHORT)
    assert not parsed and len(errors) == 1
    assert '« LUC » et « GWP »' in errors[0] and 'nom COMPLET' in errors[0]
    assert not any(m in errors[0] for m in TEAM_QUESTION_MARKERS)
    assert import_questions([('m.csv', TEXT.encode())], SHORT, check_team=True)['equipe'] == []


def test_single_team_file_still_asks_for_its_team():
    text = 'periode;chrono;bonnet;action;resultat\n1;7:30;7;tir;but\n'
    _, _, errors, _ = merge_csv_files([('m.csv', text.encode())], aliases=SHORT)
    assert "fichier d'une seule équipe" in errors[0]
