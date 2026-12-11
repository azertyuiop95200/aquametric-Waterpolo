"""P2-296 : extraits / images d'analyse dont la fiche existe en base mais dont le fichier a disparu (dossier de preuves
effacé, base conservée) n'étaient jamais recréés : ``_artifact_exists`` ne regardait que la base. Ils sont maintenant
retirés puis recréés depuis la vidéo importée (analyse relancée ou export .zip), sans doublon."""
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"


def _match_id():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2296-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    return int(r.headers["location"].split("/")[2])


def test_missing_deep_media_is_recreated_without_duplicate(tmp_path, monkeypatch):
    import services.deep_analysis_sequences as deep
    from db import SessionLocal
    from models import Match, MediaArtifact

    upload_dir, evidence_dir = tmp_path / "up", tmp_path / "ev"
    upload_dir.mkdir()
    evidence_dir.mkdir()
    (upload_dir / "match.mp4").write_bytes(b"video")
    (evidence_dir / "kept.jpg").write_bytes(b"jpg")
    target = deep._target(kind="score_change", second=30.0, title="Changement de score", summary="À vérifier",
                          confidence=0.5)
    monkeypatch.setattr(deep, "collect_sequence_targets", lambda db, match, max_total=72: [target])
    made = []

    def fake_media(prefix):
        def create(source, out_dir, second, **kw):
            name = f"{prefix}_{len(made)}.bin"
            (Path(out_dir) / name).write_bytes(b"x")
            made.append(name)
            return SimpleNamespace(filename=name, mime_type="video/mp4", start_second=second - 2,
                                   end_second=second + 3)
        return create
    monkeypatch.setattr(deep, "create_clip", fake_media("clip"))
    monkeypatch.setattr(deep, "create_screenshot", fake_media("shot"))

    match_id = _match_id()
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        match.video_source, match.video_path = "upload", "match.mp4"
        common = dict(match_id=match_id, second=30.0, start_second=28.0, end_second=33.0, title="t", mime_type="")
        db.add(MediaArtifact(artifact_type="clip", source="analysis_deep_score_change", file_path="gone.mp4", **common))
        db.add(MediaArtifact(artifact_type="screenshot", source="analysis_deep_score_change_focus",
                             file_path="kept.jpg", **common))
        db.add(MediaArtifact(artifact_type="clip", source="manual_upload", file_path="other_gone.mp4", **common))
        db.commit()

        deep.materialize_deep_sequence_pack(db, match, upload_dir, evidence_dir, max_clips=1, max_image_targets=1,
                                            triple_frames=0)
        rows = db.query(MediaArtifact).filter(MediaArtifact.match_id == match_id).all()
        clips = [a for a in rows if a.source == "analysis_deep_score_change" and a.artifact_type == "clip"]
        assert len(clips) == 1 and (evidence_dir / clips[0].file_path).is_file()
        shots = [a for a in rows if a.source == "analysis_deep_score_change_focus"]
        assert [a.file_path for a in shots] == ["kept.jpg"]  # fichier présent : ni retiré ni recréé
        assert any(a.source == "manual_upload" for a in rows)  # hors de ce module : jamais touché
        assert made == ["clip_0.bin"]
