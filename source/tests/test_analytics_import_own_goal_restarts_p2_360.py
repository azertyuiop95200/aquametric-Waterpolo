"""P2-360 : but contre son camp, remises en jeu (corner, entre-deux) et revue vidéo (challenge) : rejetés avec la raison
et la marche à suivre (avant : « type inconnu 'own_goal' »). Le but contre son camp n'est jamais attribué à une équipe
devinée : selon les exports, l'équipe de la ligne est celle qui marque contre son camp OU celle qui en bénéficie."""
from analytics.app_bridge import merge_csv_files


def test_own_goal_is_refused_with_how_to_code_it_never_guessed():
    text = ("Period,Clock,Team,Cap,Event\n1,7:00,A,4,Own goal\n1,6:50,B,4,But contre son camp\n1,6:40,A,3,OG\n"
            "1,6:30,B,,CSC\n1,6:00,A,5,Goal\n")
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert [(e['type'], e['issue'], e['equipe']) for e in parsed] == [('tir', 'but', 'A')]  # aucun but deviné
    assert len(errors) == 4 and not any('type inconnu' in e for e in errors), errors
    assert all('contre son camp' in e and 'jamais deviné' in e and 'manque au score' in e for e in errors)


def test_recommended_own_goal_coding_is_accepted_for_the_beneficiary_team():
    text = "Period,Clock,Team,Cap,Event,Note\n1,5:20,B,,Goal,contre son camp\n"
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert not errors and [(e['equipe'], e['issue'], e['joueur'], e['note']) for e in parsed] == [
        ('B', 'but', '', 'contre son camp')]


def test_restarts_and_video_review_are_refused_with_the_reason():
    text = ("Period,Clock,Team,Cap,Event\n1,7:00,A,,Corner\n1,6:50,,,Neutral throw\n1,6:40,A,,Entre-deux\n"
            "1,6:30,B,1,Goal throw\n1,6:20,A,,Challenge\n1,6:10,B,,Video review\n1,6:00,A,4,Turnover\n")
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert [e['type'] for e in parsed] == ['perte']
    assert len(errors) == 6 and not any('type inconnu' in e for e in errors), errors
    assert all('remise en jeu' in e for e in errors[:4]) and all('revue vidéo' in e for e in errors[4:])
