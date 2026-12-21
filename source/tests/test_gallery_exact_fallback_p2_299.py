"""P2-299 : la galerie (seule affichée par le rapport) ne lisait que ses propres extraits ``analysis_deep_*`` : au-delà
de son quota d'extraits, une « preuve exacte » découpée pour le même instant restait cachée (« extrait non
disponible »). Elle est maintenant montrée ; jamais un média d'un autre instant."""
import os
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"


def test_gallery_shows_exact_evidence_when_it_has_no_clip(monkeypatch):
    from fastapi.testclient import TestClient
    from main import app
    import analysis_product_routes as apr
    import services.deep_analysis_sequences as deep
    from db import SessionLocal
    from models import Match, MediaArtifact

    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2299-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    evidence = Path(os.getenv("EVIDENCE_DIR", Path(deep.__file__).resolve().parents[1] / "evidence"))
    evidence.mkdir(parents=True, exist_ok=True)
    files = {}
    for key in ("clip40", "shot40", "clip90"):
        files[key] = f"p2299_{uuid.uuid4().hex}.bin"
        (evidence / files[key]).write_bytes(b"x")
    with SessionLocal() as db:
        db.add(MediaArtifact(match_id=match_id, artifact_type="clip", analysis_type="action", title="Candidat",
                             note="Candidat automatique, non promu en fait confirmé.", second=40.1, start_second=37.6,
                             end_second=44.6, file_path=files["clip40"], source="analysis_exact_candidate"))
        db.add(MediaArtifact(match_id=match_id, artifact_type="screenshot", analysis_type="action", title="Image",
                             second=40.1, start_second=40.1, end_second=40.1, file_path=files["shot40"],
                             source="analysis_exact_candidate"))
        db.add(MediaArtifact(match_id=match_id, artifact_type="clip", analysis_type="action", title="Autre",
                             second=90.0, start_second=87, end_second=94, file_path=files["clip90"],
                             source="analysis_exact_candidate"))
        db.commit()
    targets = [deep._target(kind="automatic", second=s, title="Tir possible", summary="À vérifier", confidence=0.5)
               for s in (40.0, 60.0)]
    monkeypatch.setattr(deep, "collect_sequence_targets", lambda db, match, max_total=72: list(targets))
    with SessionLocal() as db:
        cards = deep.sequence_gallery(db, db.get(Match, match_id))
    at40, at60 = cards
    assert at40["clip_url"] and at40["downloadable"] and len(at40["screenshot_urls"]) == 1
    assert (at40["start_second"], at40["end_second"]) == (37.6, 44.6)
    assert at60["clip_url"] == "" and at60["screenshot_urls"] == []  # rien d'un autre instant
    assert deep.sequence_summary(cards)["downloadable_clips"] == 1
