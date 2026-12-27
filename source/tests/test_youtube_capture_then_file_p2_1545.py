"""P2-1545 : match capturé par lien YouTube (partie 1 = Q1–Q2), puis fichier vidéo des Q3–Q4 ajouté (« Ajouter la vidéo
du match »). Le fichier remplace le lien : le rapport disait « Périodes Q1, Q2 absentes de la vidéo » sans un mot de la
capture qui les avait lues (score 1–0). Désormais dit, sans rien fusionner ni compter."""
import json
import uuid

from services.analysis_diagnostics import youtube_captures_not_in_file

P = 480


def _row(second, period, clock, left, right):
    return {"second": float(second), "home_score": left, "away_score": right, "ocr_confidence": .9, "period": period,
            "clock_seconds": clock, "raw_text": f"GRANVILLE {left} - {right} LILLE"}


def _half(first_period, goal_at, before, after_goal):
    rows = []
    for period in (first_period, first_period + 1):
        for g in range(0, P, 10):
            v = (period - first_period) * P + g
            left, right = after_goal if v >= goal_at else before
            rows.append(_row(v + .3, period, P - g, left, right))
    return rows


YT = _half(1, 240, (0, 0), (1, 0))     # capture du lien : Q1–Q2, but de Granville
FILE = _half(3, 300, (1, 0), (1, 1))   # fichier importé : Q3–Q4, but de Lille


def test_periodes_lues_sur_la_capture_seulement_dites():
    found = youtube_captures_not_in_file([{"part": 1, "observations": YT}], FILE)
    assert found["periods"] == [1, 2] and found["parts"][0]["last_score"] == [1, 0]
    assert ("Capture du lien YouTube non reprise dans ce rapport (partie 1 du lien : Q1, Q2 lues au tableau, dernier "
            "score lu 1–0 en Q2)" in found["note"])
    assert "Rien n’en est compté ici" in found["note"]


def test_rien_si_le_fichier_couvre_tout_ou_n_est_pas_encore_analyse():
    whole = YT + [dict(r, second=r["second"] + 2 * P) for r in FILE]
    assert youtube_captures_not_in_file([{"part": 1, "observations": YT}], whole) is None
    assert youtube_captures_not_in_file([{"part": 1, "observations": YT}], []) is None
    assert youtube_captures_not_in_file([], FILE) is None


def test_page_resultat_de_bout_en_bout(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis, Match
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
    before = client.get(f"/matches/{mid}/analysis/result").text
    assert "non reprise dans ce rapport" not in before  # agrégat des captures : rien à dire
    r = client.post(f"/matches/{mid}/video/attach", files=[("video_file", ("Q3Q4.mp4", tiny_mp4(40), "video/mp4"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "non reprise dans ce rapport" not in page  # fichier pas encore analysé : rien affirmé
    with SessionLocal() as db:
        assert db.get(Match, mid).video_source == "upload"
        db.add(AutonomousAnalysis(match_id=mid, observations_json=json.dumps(FILE)))
        db.commit()
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "Périodes Q1, Q2 absentes de la vidéo" in page
    assert ("Capture du lien YouTube non reprise dans ce rapport (partie 1 du lien : Q1, Q2 lues au tableau, dernier "
            "score lu 1–0 en Q2)") in page
