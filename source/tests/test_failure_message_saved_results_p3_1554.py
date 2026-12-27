"""P3-1554 : analyse d'un fichier importé qui échoue.

(a) Panne AVANT tout enregistrement : le message disait « Consulte les résultats enregistrés et relance l’analyse », et la page
ajoutait juste après « Aucune lecture du tableau de score ni aucun candidat automatique n’a été enregistré » (contradiction).
(b) Panne APRÈS l'enregistrement de la lecture du tableau (extraits vidéo) : la page disait « échec de l’analyse de la vidéo
importée (détail ci-dessous) » mais aucun détail n'était écrit au-dessus des résultats partiels."""
import json
import re
import uuid

from tests.test_link_capture_superseded_by_file_p1_1549 import YT


def _match(monkeypatch, run, materialize):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", run)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", materialize)
    from tests.test_agent_import_pipeline import _client
    from tests.tiny_video import tiny_mp4
    client = _client()
    r = client.post("/matches", data={"team_name": "Granville", "category": "Women",
                                      "opponent": f"Lille {uuid.uuid4().hex[:6]}"},
                    files=[("video_file", ("Match.mp4", tiny_mp4(40), "video/mp4"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    return client, mid


def _save_readings(db, match, *a, **kw):
    from models import AutonomousAnalysis
    db.add(AutonomousAnalysis(match_id=match.id, observations_json=json.dumps(YT), status="complete",
                              engine_version="test"))
    db.commit()


def _boom(*a, **kw):
    raise RuntimeError("panne")


def _text(html):
    html = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_failure_message_says_whether_results_were_saved():
    from video_action_routes import _failure_message
    before = _failure_message(RuntimeError("x"))
    assert before.startswith("Le traitement s’est interrompu.") and "relance l’analyse" in before
    assert "résultats enregistrés" not in before
    after = _failure_message(RuntimeError("x"), stats_saved=True)
    assert "extraits vidéo" in after and "déjà enregistrée" in after and "relance l’analyse" in after
    # Vidéo illisible (P1-344) : message inchangé quand rien n'est enregistré.
    assert "Fichier vidéo illisible" in _failure_message(RuntimeError("frames cannot be decoded"))


def test_failed_before_results_no_contradiction(monkeypatch):
    client, mid = _match(monkeypatch, _boom, lambda *a, **kw: None)
    page = _text(client.get(f"/matches/{mid}/analysis/result").text)
    assert "L’analyse automatique a échoué" in page
    assert "Le traitement s’est interrompu. Pour réessayer, relance l’analyse." in page
    assert "Consulte les résultats enregistrés" not in page


def test_failed_after_stats_says_why_above_partial_results(monkeypatch):
    client, mid = _match(monkeypatch, _save_readings, _boom)
    html = client.get(f"/matches/{mid}/analysis/result").text
    assert 'id="analysisFailedAfterStats"' in html
    page = _text(html)
    assert "échec de l’analyse de la vidéo importée (détail ci-dessous)" in page
    assert "L’analyse automatique s’est arrêtée avant la fin : Le traitement s’est interrompu pendant la préparation des " \
           "extraits vidéo" in page
    assert "Résultats automatiques partiels" in page
    assert "L’analyse automatique a échoué" not in page


def test_successful_analysis_has_no_failure_line(monkeypatch):
    client, mid = _match(monkeypatch, _save_readings, lambda *a, **kw: None)
    html = client.get(f"/matches/{mid}/analysis/result").text
    assert 'id="analysisFailedAfterStats"' not in html and "s’est interrompu" not in html
