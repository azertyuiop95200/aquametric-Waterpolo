"""P2-297 : l'export .zip découpait dans la requête tous les extraits manquants (40 buts vérifiés ajoutés après
l'analyse = 122 s de ffmpeg avant le premier octet). Au-delà de quelques extraits, ils sont préparés en tâche de fond ;
le .zip part tout de suite et le dit (05_evidence/EXTRAITS_EN_PREPARATION.txt)."""
import io
import os
import uuid
import zipfile
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"


def _setup(monkeypatch, n_targets):
    from fastapi.testclient import TestClient
    from main import app
    import analysis_product_routes as apr
    import services.deep_analysis_sequences as deep
    from db import SessionLocal
    from models import Match

    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2297-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    name = f"p2297_{uuid.uuid4().hex[:8]}.mp4"
    Path(apr.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    (Path(apr.UPLOAD_DIR) / name).write_bytes(b"video")
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        match.video_source, match.video_path = "upload", name
        db.commit()
    targets = [deep._target(kind="score_change", second=10.0 + 20 * i, title="But", summary="À vérifier",
                            confidence=0.5) for i in range(n_targets)]
    monkeypatch.setattr(deep, "collect_sequence_targets", lambda db, match, max_total=72: list(targets))
    made = []

    def create(source, out_dir, second, **kw):
        fname = f"p2297_{uuid.uuid4().hex}.bin"
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        (Path(out_dir) / fname).write_bytes(b"x")
        made.append(fname)
        return SimpleNamespace(filename=fname, mime_type="video/mp4", start_second=second - 2, end_second=second + 3)
    monkeypatch.setattr(deep, "create_clip", create)
    monkeypatch.setattr(deep, "create_screenshot", create)
    started = []
    monkeypatch.setattr(apr, "_start_export_media", lambda mid: started.append(mid) or True)
    return client, match_id, made, started


def _notice(content):
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        names = [n for n in z.namelist() if n.endswith("05_evidence/EXTRAITS_EN_PREPARATION.txt")]
        return z.read(names[0]).decode() if names else ""


def test_many_missing_media_are_prepared_in_background(monkeypatch):
    client, match_id, made, started = _setup(monkeypatch, n_targets=5)  # 5 clips + 15 images
    r = client.get(f"/matches/{match_id}/analysis/export.zip")
    assert r.status_code == 200
    assert made == [] and started == [match_id]
    text = _notice(r.content)
    assert text.startswith("20 extraits") and "retélécharger" in text


def test_few_missing_media_are_cut_inline_and_count_matches(monkeypatch):
    import services.deep_analysis_sequences as deep
    import analysis_product_routes as apr
    from db import SessionLocal
    from models import Match
    client, match_id, made, started = _setup(monkeypatch, n_targets=1)  # 1 clip + 3 images
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert deep.pending_local_media(db, match, apr.UPLOAD_DIR, apr.EVIDENCE_DIR, **apr.EXPORT_MEDIA) == 4
    r = client.get(f"/matches/{match_id}/analysis/export.zip")
    assert r.status_code == 200 and started == [] and len(made) == 4 and _notice(r.content) == ""
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert deep.pending_local_media(db, match, apr.UPLOAD_DIR, apr.EVIDENCE_DIR, **apr.EXPORT_MEDIA) == 0
    assert _notice(client.get(f"/matches/{match_id}/analysis/export.zip").content) == "" and len(made) == 4
