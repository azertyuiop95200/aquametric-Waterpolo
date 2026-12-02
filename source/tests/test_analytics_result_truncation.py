"""Page résultat : une liste tronquée le dit (jamais 30 candidats présentés comme la liste complète)."""
from pathlib import Path

import jinja2

TEMPLATE = Path(__file__).resolve().parents[1] / 'templates' / 'analysis_result_clean_v2.html'


def _candidates_section():
    src = TEMPLATE.read_text(encoding='utf-8')
    start = src.index('<h2>Candidats IA à confirmer</h2>')
    return src[start:src.index('</section>', start)]


def _render(n):
    cands = [dict(second=10.0 * i, event_type='shot', summary='tir possible', confidence_label='faible',
                  confidence=0.3, partie=None) for i in range(n)]
    return jinja2.Environment().from_string(_candidates_section()).render(automatic={'candidates': cands}, video_prefix='')


def test_truncated_candidate_list_says_so():
    html = _render(31)
    assert html.count('class="candidate"') == 30
    assert 'id="candidatesTruncated"' in html and 'sur 31' in html and 'auto_candidates.csv' in html


def test_short_candidate_list_has_no_truncation_note():
    assert 'candidatesTruncated' not in _render(30)
