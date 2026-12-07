"""Page résultat : une liste tronquée le dit (jamais 30 candidats présentés comme la liste complète)."""
from pathlib import Path

import jinja2

from services.rating_labels import install_rating_labels

TEMPLATE = Path(__file__).resolve().parents[1] / 'templates' / 'analysis_result_clean_v2.html'


def _env():
    """Même environnement que la page réelle (libellés français installés, P2-162)."""
    env = jinja2.Environment()
    install_rating_labels(env)
    return env


def _candidates_section():
    src = TEMPLATE.read_text(encoding='utf-8')
    start = src.index('<h2>Candidats IA à confirmer</h2>')
    return src[start:src.index('</section>', start)]


def _render(n):
    cands = [dict(second=10.0 * i, event_type='shot', summary='tir possible', confidence_label='faible',
                  confidence=0.3, partie=None) for i in range(n)]
    return _env().from_string(_candidates_section()).render(automatic={'candidates': cands}, video_prefix='')


def test_truncated_candidate_list_says_so():
    html = _render(31)
    assert html.count('class="candidate"') == 30
    assert 'id="candidatesTruncated"' in html and 'sur 31' in html and 'auto_candidates.csv' in html


def test_short_candidate_list_has_no_truncation_note():
    assert 'candidatesTruncated' not in _render(30)


def test_missing_confidence_is_not_shown_as_zero():
    src = TEMPLATE.read_text(encoding='utf-8')
    cands = [dict(second=12.0, event_type='shot', summary='tir possible', confidence_label='faible', confidence=None,
                  partie=None)]
    html = _env().from_string(_candidates_section()).render(automatic={'candidates': cands}, video_prefix='')
    assert 'score non renseigné' in html and '0.00' not in html
    start = src.index('Séquence à vérifier')
    line = src[src.rindex('<p', 0, start):src.index('</p>', start) + 4]
    out = _env().from_string(line).render(s=dict(kind='candidate', confidence=None, start_second=1.0,
                                                                  end_second=2.0))
    assert 'confiance non renseignée' in out and '0 %' not in out
    ok = _env().from_string(line).render(s=dict(kind='candidate', confidence=0.42, start_second=1.0,
                                                                 end_second=2.0))
    assert 'confiance 42 %' in ok
