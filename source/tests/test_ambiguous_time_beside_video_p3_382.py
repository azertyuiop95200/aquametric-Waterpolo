"""P3-382 : colonne « Temps » ambiguë À CÔTÉ d'une colonne vidéo — le message de refus doit nommer le choix du sens."""
from analytics.app_bridge import merge_csv_files


def _errors(text):
    return merge_csv_files([('stats.csv', text)], conflicts=[])[2]


def test_ambiguous_time_with_video_column_names_the_time_choice():
    errors = _errors('Periode,Temps,Equipe,Bonnet,Action,Video\n1,7:50,A,5,but,0:10\n1,7:30,B,3,tir,0:20\n')
    text = ' '.join(errors)
    assert 'temps vidéo' in text  # la piste vidéo reste citée
    assert 'ne dit pas lequel' in text and 'choisir à l\'import le sens de la colonne « Temps »' in text


def test_video_column_alone_keeps_previous_message():
    text = ' '.join(_errors('Periode,Equipe,Bonnet,Action,Video\n1,A,5,but,0:10\n'))
    assert 'temps vidéo' in text and 'ne dit pas lequel' not in text


def test_ambiguous_time_alone_unchanged():
    text = ' '.join(_errors('Periode,Temps,Equipe,Bonnet,Action\n1,7:50,A,5,but\n'))
    assert 'ne dit pas lequel' in text and 'temps vidéo' not in text
