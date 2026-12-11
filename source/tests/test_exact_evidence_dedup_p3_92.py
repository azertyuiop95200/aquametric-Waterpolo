"""P3-92 : chaque candidat automatique d'une vidéo importée avait DEUX extraits et DEUX images identiques
(« preuve exacte » + galerie profonde, seule affichée par le rapport) — ≈ 1,5 s de ffmpeg perdue par candidat, .zip
alourdi. Les preuves exactes ne découpent plus un instant déjà couvert par la galerie ; les autres restent découpés."""
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"


def test_exact_pack_skips_moments_already_in_the_gallery(monkeypatch):
    from fastapi.testclient import TestClient
    from main import app
    import analysis_product_routes as apr
    import services.analysis_product as ap
    from db import SessionLocal
    from models import AutonomousAnalysis, AutonomousEventCandidate, Match, MediaArtifact

    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p392-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    name = f"p392_{uuid.uuid4().hex[:8]}.mp4"
    Path(apr.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    Path(apr.EVIDENCE_DIR).mkdir(parents=True, exist_ok=True)
    (Path(apr.UPLOAD_DIR) / name).write_bytes(b"video")
    deep_clip, deep_shot = f"p392_{uuid.uuid4().hex}.mp4", f"p392_{uuid.uuid4().hex}.jpg"
    for f in (deep_clip, deep_shot):
        (Path(apr.EVIDENCE_DIR) / f).write_bytes(b"x")
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        match.video_source, match.video_path = "upload", name
        auto = AutonomousAnalysis(match_id=match_id)
        db.add(auto)
        db.flush()
        for second in (10.0, 50.0):
            db.add(AutonomousEventCandidate(analysis_id=auto.id, match_id=match_id, second=second,
                                            event_type="possible_shot", confidence_score=0.6, summary="À vérifier"))
        db.add(MediaArtifact(match_id=match_id, artifact_type="clip", analysis_type="action", title="Galerie",
                             second=10.2, start_second=5, end_second=15, file_path=deep_clip,
                             source="analysis_deep_automatic"))
        db.add(MediaArtifact(match_id=match_id, artifact_type="screenshot", analysis_type="action", title="Galerie",
                             second=10.2, start_second=10.2, end_second=10.2, file_path=deep_shot,
                             source="analysis_deep_automatic_focus"))
        db.commit()

    made = []

    def create(source, out_dir, second, **kw):
        fname = f"p392_{uuid.uuid4().hex}.bin"
        (Path(out_dir) / fname).write_bytes(b"x")
        made.append(second)
        return SimpleNamespace(filename=fname, mime_type="video/mp4", start_second=second - 2, end_second=second + 3)
    monkeypatch.setattr(ap, "create_clip", create)
    monkeypatch.setattr(ap, "create_screenshot", create)

    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert ap.pending_exact_evidence(db, match, apr.UPLOAD_DIR, max_candidates=28) == 2
        ap.build_exact_evidence_pack(db, match, apr.UPLOAD_DIR, apr.EVIDENCE_DIR, max_candidates=28)
    assert made == [50.0, 50.0]  # 1 extrait + 1 image, seulement pour l'instant non couvert

    # Fichier de la galerie disparu du disque : l'instant n'est plus couvert, il est découpé.
    (Path(apr.EVIDENCE_DIR) / deep_clip).unlink()
    with SessionLocal() as db:
        ap.build_exact_evidence_pack(db, db.get(Match, match_id), apr.UPLOAD_DIR, apr.EVIDENCE_DIR, max_candidates=28)
    assert made == [50.0, 50.0, 10.0]


def test_upload_pipeline_cuts_gallery_before_exact_evidence():
    import inspect
    import video_action_routes as var
    src = inspect.getsource(var._upload_analysis)
    assert src.index("materialize_deep_sequence_pack(db") < src.index("build_exact_evidence_pack(db")
