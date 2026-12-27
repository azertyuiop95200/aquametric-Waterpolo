"""P1-1551 : match capturé par lien YouTube, puis fichier vidéo ajouté dont l'analyse ÉCHOUE (vrai job en échec). Avant :
« échec de l’analyse de la vidéo importée (détail ci-dessous) », mais dessous « Analyse sans mesures sportives … La fin du
traitement ne signifie pas … » sans le message de l'échec (l'analyse de la capture, mise de côté par P1-1549, comptait
encore comme analyse enregistrée). Désormais : « L’analyse automatique a échoué » et son message, pour le fichier."""
import json
import uuid

from tests.test_link_capture_superseded_by_file_p1_1549 import YT


def _match_capture_puis_fichier(monkeypatch, run):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", run)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis
    from tests.test_agent_import_pipeline import _client
    from tests.tiny_video import tiny_mp4
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": "https://youtu.be/AAAAAAAAAAA"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB\n"
    assert client.post(f"/matches/{mid}/youtube/parts", data={"links": links}, follow_redirects=False).status_code == 303
    with SessionLocal() as db:
        auto = AutonomousAnalysis(match_id=mid, observations_json=json.dumps(YT))
        db.add(auto)
        db.flush()
        db.add(MatchCapturePart(match_id=mid, session_id=f"u_m{mid}_1{uuid.uuid4().hex[:6]}", part=1, offset_s=0.0,
                                autonomous_id=auto.id))
        db.commit()
    r = client.post(f"/matches/{mid}/video/attach", files=[("video_file", ("Match.mp4", tiny_mp4(40), "video/mp4"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, mid


def test_analyse_du_fichier_echouee_dit_l_echec(monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("panne du moteur")
    client, mid = _match_capture_puis_fichier(monkeypatch, boom)
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "échec de l’analyse de la vidéo importée (détail ci-dessous)" in page
    assert 'id="analysisFailed"' in page
    assert "Le traitement s’est interrompu." in page
    assert "n’a été enregistré pour le fichier vidéo importé." in page
    assert "Analyse sans mesures sportives" not in page and "La fin du traitement ne signifie pas" not in page
    assert "pas encore enregistrée : les lectures du tableau connues jusqu’ici viennent de la capture" in page
    assert "950,3 s" not in page


def test_sans_analyse_du_fichier_pas_de_traitement_dit(monkeypatch):
    client, mid = _match_capture_puis_fichier(monkeypatch, lambda *a, **kw: None)
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "Analyse sans mesures sportives" not in page
    assert 'id="analysisNotRun"' in page and 'id="analysisFailed"' not in page
