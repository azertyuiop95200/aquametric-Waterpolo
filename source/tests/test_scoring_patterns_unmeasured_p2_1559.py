"""P2-1559 : match sans aucun événement vérifié (vidéo analysée, tableau lu 1–1, non codé) : 02_kpis/scoring_patterns.json
du dossier .zip disait « goals: 0, shots: 0 » pour les deux équipes — un zéro là où rien n'est mesuré. Désormais null
(non mesuré) avec une note ; la carte « Buts observés » du rapport affiche « – »."""
import io
import json
import re
import uuid
import zipfile


def test_export_zip_sans_evenement_buts_non_mesures(monkeypatch):
    import services.complete_analysis_runner as complete
    from tests.test_link_capture_superseded_by_file_p1_1549 import FULL

    def run(db, match, *a, **kw):
        from models import AutonomousAnalysis
        db.add(AutonomousAnalysis(match_id=match.id, observations_json=json.dumps(FULL), status="complete",
                                  engine_version="test"))
        db.commit()

    monkeypatch.setattr(complete, "run_complete_analysis", run)
    from tests.test_agent_import_pipeline import _client
    from tests.tiny_video import tiny_mp4
    client = _client()
    r = client.post("/matches", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}"},
                    files=[("video_file", ("Match.mp4", tiny_mp4(40), "video/mp4"))], follow_redirects=False)
    mid = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    client.post(f"/matches/{mid}/analysis/start", data={"include_audio": "1"}, follow_redirects=False)
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{mid}/analysis/export.zip").content))
    name = next(n for n in z.namelist() if n.endswith("02_kpis/scoring_patterns.json"))
    data = json.loads(z.read(name))
    for side in ("team", "opponent"):
        assert data[side]["goals"] is None and data[side]["shots"] is None, data[side]
        assert data[side]["data_quality"]["goals"] is None and data[side]["measured"] is False
        assert "non mesurés" in data[side]["data_quality"]["note"]


def test_carte_buts_observes_tiret():
    from jinja2 import Environment, FileSystemLoader
    env = Environment(loader=FileSystemLoader("templates"))
    env.globals["pct"] = lambda v: "–" if v is None else f"{v} %"
    side = {"label": "A", "goals": None, "shots": None, "conversion_pct": None, "phase_rows": [], "top_scorers": [],
            "positive_habits": [], "negative_habits": [], "tendencies": [], "goal_sequences": [],
            "data_quality": {"readiness": "LOW", "phase_coverage_pct": None, "identified_scorers": None,
                             "scorer_coverage_pct": None}}
    hist = {"match_count": 0, "goals": 0, "losses": 0, "goal_phase_distribution": [], "avg_goals_for": None,
            "quarter_profile": [], "top_scorers": [], "contract": ""}
    html = env.get_template("_analysis_scoring_patterns.html").render(
        scoring_patterns={"team": side, "opponent": dict(side, label="B"), "contract": "", "team_owned_history": hist,
                          "team_public_history": hist, "opponent_public_history": hist},
        match=type("M", (), {"team": type("T", (), {"name": "A"})(), "opponent": "B"})())
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    assert "Buts observés – " in text and "None" not in text


def test_readme_statistiques_dit_le_score_lu(monkeypatch):
    """P3-1560 : 07_statistiques/README.txt disait seulement « ne repose sur aucune donnée » alors que le rapport
    statistique dit le dernier score lu au tableau (P2-1558)."""
    import services.complete_analysis_runner as complete
    from tests.test_link_capture_superseded_by_file_p1_1549 import FULL

    def run(db, match, *a, **kw):
        from models import AutonomousAnalysis
        db.add(AutonomousAnalysis(match_id=match.id, observations_json=json.dumps(FULL), status="complete",
                                  engine_version="test"))
        db.commit()

    monkeypatch.setattr(complete, "run_complete_analysis", run)
    from tests.test_agent_import_pipeline import _client
    from tests.tiny_video import tiny_mp4
    client = _client()
    r = client.post("/matches", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}"},
                    files=[("video_file", ("Match.mp4", tiny_mp4(40), "video/mp4"))], follow_redirects=False)
    mid = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    client.post(f"/matches/{mid}/analysis/start", data={"include_audio": "1"}, follow_redirects=False)
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{mid}/analysis/export.zip").content))
    readme = z.read(next(n for n in z.namelist() if n.endswith("07_statistiques/README.txt"))).decode()
    assert "ne repose sur aucune donnée" in readme and "Score lu au tableau par l’analyse vidéo" in readme
