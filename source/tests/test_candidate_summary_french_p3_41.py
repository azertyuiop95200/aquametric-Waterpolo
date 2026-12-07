"""P3-41 : résumés de candidats affichés dans le rapport principal en français, décimales à la virgule
(« Instant affiné par la vision : 12,5 s », « Fenêtre visuelle active estimée sur 6,5 s »), plus de texte anglais
« Dense vision refinement: focus=12.5s »."""
import json
from pathlib import Path
from types import SimpleNamespace

from services.complete_analysis_runner import _refine_score_change_focus

ROOT = Path(__file__).resolve().parents[1]


class _Db:
    def __init__(self, *batches):
        self.batches = list(batches)
        self.commits = 0

    def scalars(self, _query):
        rows = self.batches.pop(0)
        return SimpleNamespace(all=lambda: rows)

    def commit(self):
        self.commits += 1


def _candidate(summary):
    return SimpleNamespace(
        event_type="goal_candidate", second=10.0, confidence_score=0.5, confidence_label="moyenne",
        evidence_json=json.dumps({"bracket_start_second": 10.0, "bracket_end_second": 20.0}), summary=summary,
    )


def test_refined_summary_in_french_with_comma():
    samples = [SimpleNamespace(second=12.5, action_score=0.8, active_score=0.4),
               SimpleNamespace(second=15.0, action_score=0.2, active_score=0.1)]
    cand = _candidate("Changement de score lu (à vérifier). Dense vision refinement: focus=11.0s from 3 sampled frames inside the OCR bracket.")
    db = _Db(samples, [cand])
    assert _refine_score_change_focus(db, SimpleNamespace(id=1), SimpleNamespace(id=2)) == 1
    assert cand.second == 12.5
    assert "Dense vision" not in cand.summary and "focus=" not in cand.summary
    assert cand.summary.startswith("Changement de score lu (à vérifier).")
    assert "Instant affiné par la vision : 12,5 s (2 images échantillonnées" in cand.summary
    assert "à vérifier" in cand.summary


def test_refined_summary_not_duplicated_on_rerun():
    samples = [SimpleNamespace(second=12.5, action_score=0.8, active_score=0.4)]
    cand = _candidate("Score lu.")
    _refine_score_change_focus(_Db(samples, [cand]), SimpleNamespace(id=1), SimpleNamespace(id=2))
    _refine_score_change_focus(_Db(samples, [cand]), SimpleNamespace(id=1), SimpleNamespace(id=2))
    assert cand.summary.count("Instant affiné par la vision") == 1
    assert "(1 image échantillonnée" in cand.summary


def test_sequence_summaries_use_french_decimals():
    src = (ROOT / "services" / "deep_analysis_sequences.py").read_text(encoding="utf-8")
    assert "estimée sur {dec(duration)} s." in src
    assert "action={float(" not in src and "action {dec(" in src
