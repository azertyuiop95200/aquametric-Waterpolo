"""P2-1556 : analyse du fichier RELANCÉE qui échoue avant d'enregistrer, après une première analyse réussie.

La page résultat montrait les lectures de l'analyse précédente sous « L’analyse automatique s’est arrêtée avant la fin :
Le traitement s’est interrompu. Pour réessayer, relance l’analyse. » : rien ne disait qu'elles venaient de l'analyse
précédente (elles passaient pour celles de la relance)."""
from datetime import datetime, timezone

from tests.test_failure_message_saved_results_p3_1554 import _boom, _match, _save_readings, _text


def test_failure_message_names_previous_analysis():
    from video_action_routes import FAILED_BEFORE_RESULTS, _failure_message
    at = datetime(2026, 12, 27, 21, 40, tzinfo=timezone.utc)
    msg = _failure_message(RuntimeError("x"), previous_at=at)
    assert msg.startswith("Le traitement s’est interrompu. Rien de la nouvelle analyse n’a été enregistré")
    assert "analyse précédente de ce même fichier (enregistrée le 27/12/2026 à 21:40 UTC)" in msg
    assert msg.endswith("Pour réessayer, relance l’analyse.")
    # Panne des extraits après la lecture du tableau : nouvelles lectures enregistrées, message P3-1554 inchangé.
    assert "analyse précédente" not in _failure_message(RuntimeError("x"), stats_saved=True, previous_at=at)
    # Première analyse : message inchangé.
    assert _failure_message(RuntimeError("x")) == FAILED_BEFORE_RESULTS
    # Vidéo illisible : message P1-344 gardé, phrase ajoutée.
    msg = _failure_message(RuntimeError("frames cannot be decoded"), previous_at=at)
    assert "Fichier vidéo illisible" in msg and "analyse précédente" in msg


def test_relaunched_analysis_failing_says_results_are_previous(monkeypatch):
    client, mid = _match(monkeypatch, _save_readings, lambda *a, **kw: None)
    import services.complete_analysis_runner as complete
    monkeypatch.setattr(complete, "run_complete_analysis", _boom)
    r = client.post(f"/matches/{mid}/analysis/start", data={"include_audio": "1"}, follow_redirects=False)
    assert r.status_code == 303
    page = _text(client.get(f"/matches/{mid}/analysis/result").text)
    assert "L’analyse automatique s’est arrêtée avant la fin : Le traitement s’est interrompu. Rien de la nouvelle " \
           "analyse n’a été enregistré : les lectures du tableau et candidats affichés ci-dessous sont ceux de " \
           "l’analyse précédente de ce même fichier (enregistrée le " in page
    assert "96 lectures du score" in page


def test_first_analysis_failing_unchanged(monkeypatch):
    client, mid = _match(monkeypatch, _boom, lambda *a, **kw: None)
    page = _text(client.get(f"/matches/{mid}/analysis/result").text)
    assert "Le traitement s’est interrompu. Pour réessayer, relance l’analyse." in page
    assert "analyse précédente" not in page


def _save_readings_and_candidate(db, match, *a, **kw):
    """P3-1557 : première analyse avec un changement de score candidat (résumé « candidats IA »)."""
    import json
    from models import AutonomousAnalysis, AutonomousEventCandidate
    from tests.test_link_capture_superseded_by_file_p1_1549 import YT
    analysis = AutonomousAnalysis(match_id=match.id, observations_json=json.dumps(YT), status="complete",
                                  engine_version="test")
    db.add(analysis)
    db.flush()
    db.add(AutonomousEventCandidate(analysis_id=analysis.id, match_id=match.id, second=235.0, event_type="goal_candidate",
                                    confidence_score=0.6, confidence_label="MEDIUM", summary="Changement de score lu",
                                    evidence_json="{}"))
    db.commit()


def _summary(html):
    i = html.index("<b>Analyse vidéo automatique</b>")
    return html[html.rindex("<details", 0, i):html.index("</summary>", i)]


def test_summary_with_candidates_says_last_run_failed(monkeypatch):
    """P3-1557 : avant, le résumé disait seulement « lecture du tableau, candidats IA, extraits — à vérifier »."""
    client, mid = _match(monkeypatch, _save_readings_and_candidate, lambda *a, **kw: None)
    assert "videoAnalysisLastRunFailedHint" not in _summary(client.get(f"/matches/{mid}/analysis/result").text)
    import services.complete_analysis_runner as complete
    monkeypatch.setattr(complete, "run_complete_analysis", _boom)
    client.post(f"/matches/{mid}/analysis/start", data={"include_audio": "1"}, follow_redirects=False)
    s = _summary(client.get(f"/matches/{mid}/analysis/result").text)
    assert "candidats IA" in s and "videoAnalysisLastRunFailedHint" in s
    assert "dernière analyse de la vidéo importée en échec (détail ci-dessous)" in s
