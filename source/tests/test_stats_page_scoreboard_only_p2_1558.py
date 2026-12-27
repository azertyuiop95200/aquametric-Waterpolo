"""P2-1558 : vidéo analysée (lecture du tableau enregistrée), match ni codé ni feuille importée : la page Statistiques
disait seulement « buts et score non mesurés », sans le dernier score lu au tableau (montré sur la page résultat).
Désormais dit, comme observation à vérifier (jamais un score mesuré) ; rien si les lectures viennent d'une capture
du lien mise de côté (P1-1549)."""
import json
import re
import uuid

from tests.test_link_capture_superseded_by_file_p1_1549 import FULL, YT


def _text(html):
    html = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_html_sans_cote_prouve():
    from match_stats_routes import _scoreboard_only_html
    html = _scoreboard_only_html({"left": 1, "right": 1, "second": 1910.3}, ("Granville", "Lille"),
                                 {"video_end_unfilmed": {"x": 1}})
    assert "dernier score relu 1–1 (gauche–droite du bandeau, équipes à confirmer) à 1910,3 s" in html
    assert "La vidéo s’arrête avant la fin du match." in html and "à vérifier" in html
    html = _scoreboard_only_html({"left": 2, "right": 3, "second": 10.0, "left_team": "LILLE", "right_team": "GRANVILLE"},
                                 ("Granville", "Lille"), {})
    assert "Granville 3–2 Lille (équipes d’après les noms lus sur le bandeau)" in html
    assert _scoreboard_only_html({"left": None}, ("A", "B"), {}) == ""


def test_capture_puis_fichier_analyse_puis_codage(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences

    def run(db, match, *a, **kw):
        from models import AutonomousAnalysis
        db.add(AutonomousAnalysis(match_id=match.id, observations_json=json.dumps(FULL), status="complete",
                                  engine_version="test"))
        db.commit()

    def boom(*a, **kw):
        raise RuntimeError("panne")

    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", boom)
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis
    from tests.test_agent_import_pipeline import _client
    from tests.tiny_video import tiny_mp4
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": "https://youtu.be/AAAAAAAAAAA"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    client.post(f"/matches/{mid}/youtube/parts", data={"links": "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB\n"},
                follow_redirects=False)
    with SessionLocal() as db:
        auto = AutonomousAnalysis(match_id=mid, observations_json=json.dumps(YT))
        db.add(auto)
        db.flush()
        db.add(MatchCapturePart(match_id=mid, session_id=f"u_m{mid}_1{uuid.uuid4().hex[:6]}", part=1, offset_s=0.0,
                                autonomous_id=auto.id))
        db.commit()
    page = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="scoreBoardOnly"' in page  # capture du lien seule : c'est la vidéo du match
    r = client.post(f"/matches/{mid}/video/attach", files=[("video_file", ("Match.mp4", tiny_mp4(40), "video/mp4"))],
                    follow_redirects=False)
    assert r.status_code == 303
    page = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="scoreBoardOnly"' not in page  # lectures de la capture mises de côté : rien de dit sur le fichier
    monkeypatch.setattr(complete, "run_complete_analysis", run)  # analyse du fichier : lectures, puis panne des extraits
    client.post(f"/matches/{mid}/analysis/start", data={"include_audio": "1"}, follow_redirects=False)
    page = _text(client.get(f"/matches/{mid}/statistiques").text)
    assert re.search(r"Score lu au tableau par l’analyse vidéo \(à vérifier\) : dernier score relu Granville 1–1 "
                     r"Lille \w+ \(équipes d’après les noms lus sur le bandeau\) à 1910,3 s de la vidéo — pas "
                     r"nécessairement le score final\.", page), page[:3000]
    assert "buts et score non mesurés" in page  # toujours non mesuré : ce n'est pas un codage
