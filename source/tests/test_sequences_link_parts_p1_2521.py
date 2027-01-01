"""P1-2521 (sonde 692 : lien YouTube en 2 parties capturées l'une après l'autre) : la galerie « Extraits vidéo et séquences
détaillées » et 04_sequences/sequence_manifest.csv ne lisaient que la DERNIÈRE capture : le but candidat de la partie 1
manquait, et celui de la partie 2 (41,7 s de SA vidéo) était placé à 41,7 s du match avec un lien « replay source » vers
la vidéo de la PARTIE 1. Désormais : chaque partie, instants recalés sur la chronologie du match, lien vers la bonne
vidéo, partie et instant de sa vidéo dits."""
import io
import json
import uuid
import zipfile

from tests.test_agent_import_pipeline import _client

P = 90.0
A, B = "AAAAAAAAAAA", "BBBBBBBBBBB"


def _match(client):
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis, AutonomousEventCandidate
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": f"https://youtu.be/{A}\nhttps://youtu.be/{B}"},
                    follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    for k in (1, 2):
        assert client.post(f"/api/matches/{mid}/youtube/parts/{k}/duration", json={"duration_s": P}).status_code == 200
    with SessionLocal() as db:
        for part, second, kind in ((1, 32.1, "goal_candidate_home"), (2, 41.7, "goal_candidate_away")):
            a = AutonomousAnalysis(match_id=mid, engine_version="live-frame-autonomy-v1", observations_json="[]")
            db.add(a)
            db.flush()
            db.add(AutonomousEventCandidate(analysis_id=a.id, match_id=mid, second=second, event_type=kind,
                                            confidence_score=.85, confidence_label="MODERATE",
                                            summary=f"Bandeau confirmé, partie {part}.", evidence_json="{}",
                                            source="rapid-autonomy-v1"))
            db.add(MatchCapturePart(match_id=mid, session_id=f"u_m{mid}_{part}{uuid.uuid4().hex[:6]}", part=part,
                                    offset_s=P * (part - 1), autonomous_id=a.id))
            db.commit()
    return mid


def test_galerie_et_manifeste_dans_la_chronologie_des_liens():
    from db import SessionLocal
    from models import Match
    from services.deep_analysis_sequences import sequence_gallery
    client = _client()
    mid = _match(client)
    with SessionLocal() as db:
        cards = [c for c in sequence_gallery(db, db.get(Match, mid)) if c["kind"] == "automatic"]
    got = sorted((c["second"], c.get("youtube_part"), c.get("local_second")) for c in cards)
    assert got == [(32.1, 1, 32.1), (131.7, 2, 41.7)]  # avant : seul (41.7, None, None)
    second = next(c for c in cards if c["second"] == 131.7)
    assert B in second["external_url"] and A not in second["external_url"]  # avant : lien vers la partie 1
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert 'data-youtube-part="2"' in page and "Partie 2 du lien · 00:41 dans sa vidéo" in page
    z = client.get(f"/matches/{mid}/analysis/export.zip")
    assert z.status_code == 200
    archive = zipfile.ZipFile(io.BytesIO(z.content))
    name = next(n for n in archive.namelist() if n.endswith("04_sequences/sequence_manifest.csv"))
    manifest = archive.read(name).decode("utf-8")
    assert manifest.splitlines()[0].endswith(",partie_youtube,instant_partie_s")
    assert "131.7," in manifest and B in manifest
    readme = archive.read(name.replace("sequence_manifest.csv", "README.txt")).decode("utf-8")
    assert "chronologie du match en plusieurs liens YouTube" in readme


def test_lien_unique_inchange():
    from db import SessionLocal
    from models import AutonomousAnalysis, AutonomousEventCandidate, Match
    from services.deep_analysis_sequences import collect_sequence_targets, part_analyses
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": f"https://youtu.be/{A}"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    with SessionLocal() as db:
        a = AutonomousAnalysis(match_id=mid, engine_version="live-frame-autonomy-v1", observations_json="[]")
        db.add(a)
        db.flush()
        db.add(AutonomousEventCandidate(analysis_id=a.id, match_id=mid, second=41.7, event_type="goal_candidate_away",
                                        confidence_score=.85, summary="x", evidence_json="{}"))
        db.commit()
        match = db.get(Match, mid)
        assert part_analyses(db, match, AutonomousAnalysis, a) == [(a, 0.0, None)]
        rows = [t for t in collect_sequence_targets(db, match) if t["kind"] == "automatic"]
        assert [(t["second"], t.get("youtube_part")) for t in rows] == [(41.7, None)]


def test_capture_de_partie_decoupe_aux_instants_de_sa_video():
    from services.capture_sequence_media import _capture_part_targets

    class Row:
        part, offset_s = 2, 90.0

    class Scalars:
        def __init__(self, row):
            self.row = row

        def first(self):
            return self.row

    class Db:
        def scalars(self, *_a, **_k):
            return Scalars(Row())

    class M:
        id = 1
    targets = [{"kind": "automatic", "second": 32.1, "start_second": 28.1, "end_second": 38.1, "youtube_part": 1,
                "local_second": 32.1},
               {"kind": "automatic", "second": 131.7, "start_second": 127.7, "end_second": 137.7, "youtube_part": 2,
                "local_second": 41.7}]
    out = _capture_part_targets(Db(), M(), "/x/u_m1_2abc", targets)
    assert [t["second"] for t in out] == [131.7]
    local = out[0]["_capture_target"]
    assert (local["second"], local["start_second"], local["end_second"]) == (41.7, 37.7, 47.7)


def test_rapport_coach_toutes_les_parties_p1_2525():
    """P1-2525 : rapport coach et report.json ne lisaient que la dernière capture (« 1 but candidat », instant 0:41)."""
    client = _client()
    mid = _match(client)
    data = client.get(f"/matches/{mid}/report.json").json()
    got = [(c["second"], c.get("partie"), c.get("instant_partie_s")) for c in data["auto_candidates"]
           if c["event_type"].startswith("goal_candidate_")]
    assert got == [(32.1, 1, 32.1), (131.7, 2, 41.7)]
    assert "2 buts candidats" in data["executive_summary"]
    page = client.get(f"/matches/{mid}/report").text
    assert 'data-youtube-part="2"' in page and "partie 2 du lien · 00:41 dans sa vidéo" in page


def test_doublon_retire_de_l_agregat_pas_dans_la_galerie(monkeypatch):
    """Candidat de la partie 2 retiré du rapport agrégé (doublon d'un passage revu) : pas de carte en double."""
    import services.analysis_product as product
    from db import SessionLocal
    from models import Match
    from services.deep_analysis_sequences import sequence_gallery
    client = _client()
    mid = _match(client)
    real = product.cached_snapshot

    def only_first(db, match):
        snap = dict(real(db, match))
        auto = dict(snap["automatic"])
        auto["candidates"] = [c for c in auto["candidates"] if float(c["second"]) < 90]
        snap["automatic"] = auto
        return snap
    monkeypatch.setattr(product, "cached_snapshot", only_first)
    with SessionLocal() as db:
        cards = [c for c in sequence_gallery(db, db.get(Match, mid)) if c["kind"] == "automatic"]
    assert [c["second"] for c in cards] == [32.1]


def test_interpreteur_toutes_les_parties_p3_2526():
    """P3-2526 : l'interpréteur (/autonomy) ne montrait que la dernière capture, aux instants de sa vidéo."""
    client = _client()
    mid = _match(client)
    page = client.get(f"/matches/{mid}/autonomy")
    assert page.status_code == 200
    text = page.text
    assert "00:32" in text and "02:11" in text and 'data-youtube-part="2"' in text
    assert "partie 2 du lien, 00:41 dans sa vidéo" in text
    assert "Rapport automatique agrégé de 2 parties YouTube" in text


def test_espace_d_analyse_toutes_les_parties_p3_2527():
    """P3-2527 : l'espace d'analyse (/match-analysis/{id}) ne montrait que la dernière capture."""
    client = _client()
    mid = _match(client)
    page = client.get(f"/match-analysis/{mid}")
    assert page.status_code == 200
    assert 'data-youtube-part="1"' in page.text and 'data-youtube-part="2"' in page.text
    assert "partie 2 du lien, 00:41 dans sa vidéo" in page.text


def test_api_performance_toutes_les_parties_p3_2528():
    client = _client()
    mid = _match(client)
    """P3-2528 : /api/matches/{id}/performance ne lisait que la dernière capture (41,7 s de la vidéo de la partie 2)."""
    data = client.get(f"/api/matches/{mid}/performance").json()
    found = []

    def walk(x):
        if isinstance(x, dict):
            if "score_change_candidates" in x:
                found.extend(c["second"] for c in x["score_change_candidates"])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(data)
    assert found == [32.1, 131.7]


def test_periodes_des_motifs_de_but_p3_2529():
    """P3-2529 : périodes des motifs de but lues dans la dernière capture seule (instants de sa vidéo)."""
    import json as _json
    from db import SessionLocal
    from models import AutonomousAnalysis
    from services.team_scoring_patterns import _period_at, _periods
    client = _client()
    mid = _match(client)
    with SessionLocal() as db:
        for i, a in enumerate(db.query(AutonomousAnalysis).filter_by(match_id=mid).order_by(AutonomousAnalysis.id)):
            a.periods_json = _json.dumps([{"period": i + 1, "start_second": 0, "end_second": 89.9, "confidence": "HIGH"}])
        db.commit()
        periods = _periods(db, mid)
    assert _period_at(131.7, periods) == 2 and _period_at(32.1, periods) == 1  # avant : Q2 pour 0–89,9 s, rien à 131,7 s
