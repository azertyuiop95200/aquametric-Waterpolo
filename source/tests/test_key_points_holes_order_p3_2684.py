"""P3-2684 (sonde 708 : `sonde_deux_fichiers.py --trois --sup-trou --lille-goal-unfilmed --feuilles q12 --tableaux juste
--xlsx fichiers --duree 8:00`) : points clés « P2 4:30 → fin de P2 … ; début de P3 → P3 6:57 … ; début de P2 → P2 5:58 (1 but
marqué pendant ce morceau) » : les morceaux sans but puis ceux avec but, pas dans l'ordre du match."""
from analytics import events as ev
from analytics.report import insights

TEXT = ('periode,chrono,equipe,joueur,type,issue\n1,6:00,A,4,tir,but\n2,7:00,A,4,tir,but\n2,5:00,A,7,tir,but\n'
        '2,5:20,B,9,tir,but\n')


def _text(quiet, scored):
    rows, errors = ev.load_events(TEXT)
    assert not errors, errors
    S = ev.compute(rows)
    S['trous_video_sans_but'], S['trous_video_avec_but'] = quiet, scored
    return ' '.join(insights(S))


LATE = {'periode': 2, 'periode_apres': 3, 'chrono_avant': 270, 'chrono_apres': None, 'debut': 690.0, 'fin': 960.0}
EARLY = {'periode': 1, 'periode_apres': 2, 'chrono_avant': 0, 'chrono_apres': 358, 'debut': 480.0, 'fin': 602.0, 'buts': 1}


def test_holes_in_match_order():
    text = _text([LATE], [EARLY])
    i, j = text.find('P2 5:58'), text.find('P2 4:30')
    assert -1 < i < j, text
