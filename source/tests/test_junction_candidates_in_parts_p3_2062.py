"""P3-2062 : lien YouTube en 2 parties : « Partie 1 : … 0 candidat automatique à vérifier », « Partie 2 : … 0 candidat
automatique à vérifier », puis la chronologie liste 2 candidats « partie 1 · 00:27 » (variation du tableau vue entre la
fin de la capture de la partie 1 et le début de la partie 2, ``youtube_parts`` jonction) sans que la liste des parties
le dise (sonde 646 `sonde_youtube_capture.py --parties 2 --lille-saut --recapture courte-apres --vitesse 1`)."""
import re

from jinja2 import Environment

SRC = open("templates/analysis_result_clean_v2.html", encoding="utf-8").read()
FRAG = SRC[SRC.index("{% set junction"):SRC.index("{% endif %}", SRC.index('id="youtubeJunctionCandidates"')) + 11]


def _render(candidates):
    return Environment().from_string(FRAG).render(automatic={"candidates": candidates})


def test_junction_candidates_are_named():
    html = _render([
        {"event_type": "score_change_window_home", "evidence": {"across_parts": [1, 2]}},
        {"event_type": "score_change_window_away", "evidence": {"across_parts": [1, 2]}},
        {"event_type": "goal_candidate_home", "evidence": {}},
        {"event_type": "unclassified_action_candidate"},
    ])
    text = re.sub(r"<[^>]+>", "", html)
    assert 'id="youtubeJunctionCandidates"' in html
    assert "En plus des candidats de chaque partie : 2 candidats vus entre deux parties" in text
    assert ": parties 1 et 2)" in text and text.count("parties 1 et 2") == 1


def test_nothing_without_junction_candidates():
    assert "youtubeJunctionCandidates" not in _render([{"event_type": "goal_candidate_home", "evidence": {}}])
    assert "youtubeJunctionCandidates" not in _render([])
    assert "youtubeJunctionCandidates" not in Environment().from_string(FRAG).render(automatic=None)
    assert "youtubeJunctionCandidates" not in Environment().from_string(FRAG).render()
