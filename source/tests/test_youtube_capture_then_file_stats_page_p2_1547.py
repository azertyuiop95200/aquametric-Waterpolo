"""P2-1547 : la page Statistiques dit aussi la capture du lien YouTube remplacée par le fichier vidéo importé (P2-1545).

Lien YouTube capturé (Q1–Q2), puis fichier des Q3–Q4 ajouté : la page résultat le disait depuis P2-1545, la page
Statistiques non (actions codées de Q1–Q2 comptées sans dire qu'aucune vidéo du rapport ne les filme)."""
import json
import uuid

from analytics.cli import generate_report
from tests.test_youtube_capture_then_file_p2_1545 import FILE, YT

CAP = {"parts": [{"part": 1, "periods": [1, 2], "last_score": [1, 0], "last_period": 2}], "periods": [1, 2],
       "note": " …"}
CSV = "periode,chrono,equipe,joueur,type,issue\n1,4:00,A,4,tir,but\n3,3:00,B,9,tir,but\n"


def test_avis_avec_periodes_codees():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"captures_youtube_hors_fichier": CAP})
    assert not errors
    assert 'id="capturesYoutubeHorsFichier"' in html
    assert ("Capture du lien YouTube non reprise (partie 1 du lien : P1, P2 lues au tableau, dernier score lu 1–0 en P2)"
            in html)
    assert "Les actions codées en P1 sont comptées ici, mais ne peuvent être vérifiées ni par la vidéo" in html


def test_avis_sans_action_codee_dans_ces_periodes_et_rien_sans_capture():
    csv = "periode,chrono,equipe,joueur,type,issue\n3,3:00,B,9,tir,but\n"
    html, _e = generate_report(csv, team_names=("Granville", "Lille"), meta={"captures_youtube_hors_fichier": CAP})
    assert "Aucune action de ces périodes n’est codée : elles manquent aux statistiques" in html
    html, _e = generate_report(csv, team_names=("Granville", "Lille"), meta={})
    assert "capturesYoutubeHorsFichier" not in html


def test_page_statistiques_de_bout_en_bout(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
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
    r = client.post(f"/matches/{mid}/video/attach", files=[("video_file", ("Q3Q4.mp4", tiny_mp4(40), "video/mp4"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        db.add(AutonomousAnalysis(match_id=mid, observations_json=json.dumps(FILE)))
        db.commit()
    csv = "periode,chrono,equipe,joueur,type,issue\n1,4:00,Granville,4,tir,but\n3,3:00,Lille,9,tir,but\n"
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                    files=[("files", ("journal.csv", csv.encode(), "text/csv"))])
    assert r.status_code == 303, r.text
    page = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="capturesYoutubeHorsFichier"' in page
    assert "partie 1 du lien : P1, P2 lues au tableau, dernier score lu 1–0 en P2" in page
    assert "Les actions codées en P1 sont comptées ici" in page


def test_p3_1548_recouvrements_mesures_de_deux_facons():
    """Trois liens : un recouvrement mesuré par le même chrono lu, l'autre par le chrono qui recule : la phrase ne dit
    plus « même chrono du tableau lu dans les deux » pour les deux."""
    laps = [{"parts": [1, 2], "seconds": 30.0, "junction_second": 160.0, "method": "same_clock", "kind": "youtube"},
            {"parts": [2, 3], "seconds": 25.0, "junction_second": 270.0, "method": "reversal", "kind": "youtube"}]
    html, _e = generate_report(CSV, team_names=("Granville", "Lille"), meta={"fichiers_recouvrement": laps})
    assert ("Vidéos YouTube qui se recouvrent (même chrono du tableau lu dans les deux, ou chrono qui recule à la "
            "jonction) : la vidéo 2 reprend environ 0:30 avant la fin de la vidéo 1 ; la vidéo 3 reprend environ 0:25 "
            "avant la fin de la vidéo 2") in html
