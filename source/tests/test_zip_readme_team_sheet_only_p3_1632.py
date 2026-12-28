"""P3-1632 (sonde du passage 603) : tableau de totaux par équipe importé seul, vidéo analysée : `07_statistiques/README.txt`
du dossier .zip disait « aucun codage ; le rapport ne repose sur aucune donnée (toutes les statistiques non mesurées) »
alors que rapport_statistique.html détaille ce tableau et compare ses buts au tableau de score lu (P2-1618)."""
import io
import json
import uuid
import zipfile


def test_readme_du_dossier_zip():
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis
    from tests.test_agent_import_pipeline import _client
    from tests.test_period_read_never_absent_p1_1611 import PART1, PART2
    from tests.test_youtube_capture_then_file_p2_1545 import P
    client = _client()
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB\nhttps://youtu.be/CCCCCCCCCCC"
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": links}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    assert client.post(f"/api/matches/{mid}/youtube/parts/1/duration", json={"duration_s": 2 * P}).status_code == 200
    with SessionLocal() as db:
        for part, obs, offset in ((1, PART1, 0.0), (2, PART2, 2.0 * P)):
            a = AutonomousAnalysis(match_id=mid, engine_version="live-frame-autonomy-v1", observations_json=json.dumps(obs))
            db.add(a)
            db.flush()
            db.add(MatchCapturePart(match_id=mid, session_id=f"u_m{mid}_{part}{uuid.uuid4().hex[:6]}", part=part,
                                    offset_s=offset, autonomous_id=a.id))
        db.commit()
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                    files=[("files", ("bilan.csv", b"Statistique;Granville;Lille\nButs;0;1\nTirs;14;9\n", "text/csv"))])
    assert r.status_code == 303, r.text
    zf = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{mid}/analysis/export.zip").content))
    readme = next(zf.read(n).decode("utf-8") for n in zf.namelist() if n.endswith("07_statistiques/README.txt"))
    assert "ne repose sur aucune donnée" not in readme, readme
    assert ("evenements_codes.csv : absent — aucun codage ; le rapport repose sur le tableau de totaux par équipe importé "
            "seul (sans joueuses ni chronologie : statistiques du codage non mesurées).") in readme, readme
    assert "Buts importés comparés au tableau de score lu par l’analyse vidéo : contrôle dit dans rapport_statistique.html" \
        in readme, readme
