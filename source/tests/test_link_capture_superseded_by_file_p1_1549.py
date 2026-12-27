"""P1-1549 : match capturé par lien YouTube (partie 1 = Q1–Q2), puis fichier vidéo du match ajouté (« Ajouter la vidéo
du match »). Tant que l'analyse du fichier n'est pas enregistrée (en cours, échouée, jamais lancée), la page résultat
présentait les lectures de la CAPTURE comme analyse de la vidéo importée (« Vidéo arrêtée avant la fin … à 950,3 s de
la vidéo », « but n° 1 entre 230,3 s et 240,3 s · revoir » sur le fichier) : chronologie d'une autre vidéo. Désormais
mises de côté et dites ; rien n'est supprimé."""
import json
import uuid

from services.analysis_diagnostics import link_capture_superseded_note
from tests.test_youtube_capture_then_file_p2_1545 import P, YT, _half

FULL = YT + [dict(r, second=r["second"] + 2 * P) for r in _half(3, 300, (1, 0), (1, 1))]


def test_note_dit_ce_que_la_capture_avait_lu():
    note = link_capture_superseded_note([{"part": 1, "observations": YT}])
    assert ("viennent de la capture du lien YouTube (partie 1 du lien : Q1, Q2 lues au tableau, dernier score lu 1–0 "
            "en Q2)") in note
    assert "ni utilisés pour dater les événements, contrôler le codage ou le score" in note
    assert "(partie" not in link_capture_superseded_note([{"part": 1, "observations": []}])


def test_page_resultat_de_bout_en_bout(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis, Match
    from services import analysis_product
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
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "950,3 s" in page and "pas encore enregistrée" not in page  # capture seule : affichée comme avant
    r = client.post(f"/matches/{mid}/video/attach", files=[("video_file", ("Match.mp4", tiny_mp4(40), "video/mp4"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "950,3 s" not in page and "230,3 s" not in page  # chronologie de la capture jamais montrée sur le fichier
    assert ("Analyse du fichier vidéo importé pas encore enregistrée : les lectures du tableau connues jusqu’ici viennent "
            "de la capture du lien YouTube (partie 1 du lien : Q1, Q2 lues au tableau, dernier score lu 1–0 en Q2)") in page
    with SessionLocal() as db:
        snap = analysis_product.analysis_snapshot(db, db.get(Match, mid))
        assert snap["automatic"]["observations"] == [] and len(snap["automatic"]["previous_video"]["observations"]) == len(YT)
        assert "youtube_capture_parts" not in snap
    assert client.get(f"/matches/{mid}/statistiques").status_code == 200
    with SessionLocal() as db:
        db.add(AutonomousAnalysis(match_id=mid, observations_json=json.dumps(FULL)))
        db.commit()
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "pas encore enregistrée : les lectures" not in page and "192 lectures du score" in page


def test_capture_classique_du_lien_puis_fichier_p1_1550(monkeypatch):
    """P1-1550 : capture « classique » du lien (sans partie : moteur live-frame, aucun fichier retenu) puis fichier
    ajouté : même mise de côté ; une analyse du fichier (nom du fichier inscrit) n'est jamais touchée."""
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    from db import SessionLocal
    from models import AutonomousAnalysis
    from tests.test_agent_import_pipeline import _client
    from tests.tiny_video import tiny_mp4
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": "https://youtu.be/CCCCCCCCCCC"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    with SessionLocal() as db:
        db.add(AutonomousAnalysis(match_id=mid, engine_version="live-frame-autonomy-v1", observations_json=json.dumps(YT)))
        db.commit()
    assert "950,3 s" in client.get(f"/matches/{mid}/analysis/result").text
    r = client.post(f"/matches/{mid}/video/attach", files=[("video_file", ("Match.mp4", tiny_mp4(40), "video/mp4"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "950,3 s" not in page
    assert ("viennent de la capture du lien vidéo (capture de l’onglet) (Q1, Q2 lues au tableau, dernier score lu 1–0 "
            "en Q2)") in page
    with SessionLocal() as db:  # analyse du fichier (moteur quelconque, nom du fichier inscrit à l'enregistrement)
        db.add(AutonomousAnalysis(match_id=mid, engine_version="live-frame-autonomy-v1", observations_json=json.dumps(FULL)))
        db.commit()
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "pas encore enregistrée : les lectures" not in page and "192 lectures du score" in page
