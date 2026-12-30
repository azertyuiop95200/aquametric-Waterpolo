"""P3-1980 : fin de période coupée quelques secondes après la dernière lecture du tableau : la page Statistiques disait
« P1 0:30 → fin de P1 (0:30 de jeu) » et la page résultat « au moins 27 s de jeu absentes » : deux valeurs pour le même
morceau. La page Statistiques dit maintenant « 0:30 de jeu au chrono, dont au moins 27 s non filmées » (même borne)."""
from analytics.cli import filmed_gaps
from analytics.report import _gap_len, score_flow_html


def _diag_gap(missing=26.8, before=(1, 0), after=(1, 0)):
    return {"kind": "period_end", "period": 1, "clock_before": 30, "clock_after": None, "video_elapsed_s": 3.2,
            "missing_play_s": missing, "second_before": 89.9, "second_after": 93.1,
            "score_before": list(before), "score_after": list(after)}


def _rows():
    return [{'periode': 1, 't': 100.0}, {'periode': 2, 't': 600.0}]


def test_filmed_gap_keeps_lower_bound():
    g, = filmed_gaps([_diag_gap()], _rows(), 480, quiet=True)
    assert g['fin'] - g['debut'] == 30
    assert g['non_filme_min'] == 26.8
    assert _gap_len(g) == "0:30 de jeu au chrono, dont au moins 27 s non filmées"


def test_no_lower_bound_when_equal_or_missing():
    g, = filmed_gaps([_diag_gap(missing=29.6)], _rows(), 480, quiet=True)
    assert 'non_filme_min' not in g and _gap_len(g) == "0:30 de jeu"
    d = _diag_gap()
    del d['missing_play_s']
    g, = filmed_gaps([d], _rows(), 480, quiet=True)
    assert _gap_len(g) == "0:30 de jeu"


def test_lead_time_says_lower_bound():
    gap = {'debut': 450, 'fin': 480, 'buts': 0, 'periode': 1, 'chrono_avant': 30, 'chrono_apres': None,
           'periode_apres': 2, 'non_filme_min': 26.8}
    S = {'noms': {'A': 'Granville', 'B': 'Lille'},
         'deroule_score': {'changements_en_tete': 1, 'egalisations': 0, 'ecart_max': {'A': 1, 'B': 0},
                           'temps': {'A': 120, 'B': 0, 'egalite': 60, 'total': 180},
                           'trous_score_inchange': [gap]}}
    html = score_flow_html(S)
    assert ("sur 3:00 de périodes codées, dont 0:30 au chrono non vues, au moins 27 s non filmées, où le score lu au "
            "tableau n'a pas changé (P1 0:30 → fin de P1)") in html
