"""P1-356 : nouvelle analyse avec un fichier VIDÉO et des fichiers de STATISTIQUES dans le même formulaire.

Avant : `match_new.html` a un seul formulaire ; le champ « Fichier(s) de stats » (`files`) partait avec la vidéo vers
`POST /matches` (bouton « Analyser »), qui ne lisait que `video_file` : les fichiers de statistiques étaient perdus
EN SILENCE (match créé, aucun codage, aucun message). Après : importés dans le même match (mêmes règles que
`/stats/import/new` : réglages vérifiés avant toute création, lignes rejetées listées sur la page d'import) et la
vidéo est analysée ; fichiers refusés = match et vidéo gardés, message explicite, analyse vidéo lancée quand même.
"""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import func, select

import video_action_routes
from db import SessionLocal
from main import app
from match_stats_models import MatchStatCoding, MatchStatSettings
from models import AnalysisJob, Match
from tests.tiny_video import tiny_mp4

CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,7:00,A,5,tir,but\n"
       "1,6:00,B,3,tir,arret\n"
       "2,5:00,A,7,tir,but\n")


def _client():
    client = TestClient(app)
    email = f"p1356-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/register", data={"name": "Coach", "email": email, "password": "password123"},
                    follow_redirects=False)
    assert r.status_code == 303
    return client


def _no_video_analysis(monkeypatch):
    ran = []
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **k: ran.append(a))
    return ran


def _matches(opponent):
    with SessionLocal() as db:
        return list(db.scalars(select(Match).where(Match.opponent == opponent)))


def test_video_and_stats_files_are_both_kept(monkeypatch):
    ran = _no_video_analysis(monkeypatch)
    client = _client()
    opponent = f"Adv {uuid.uuid4().hex[:6]}"
    r = client.post("/matches",
                    data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": opponent, "video_url": "",
                          "duree_periode": "7"},
                    files=[("video_file", ("match.mp4", tiny_mp4(43), "video/mp4")),
                           ("files", ("stats.csv", CSV.encode(), "text/csv"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    [match] = _matches(opponent)
    assert r.headers["location"] == f"/matches/{match.id}/statistiques?import=1"
    assert match.video_source == "upload" and match.video_path
    with SessionLocal() as db:
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == match.id))
        assert coding is not None and coding.event_count == 3
        assert db.scalar(select(MatchStatSettings).where(MatchStatSettings.match_id == match.id)) is not None
        assert db.scalar(select(func.count()).select_from(AnalysisJob)
                         .where(AnalysisJob.match_id == match.id, AnalysisJob.stage == "video_workflow")) == 1
    assert len(ran) == 1   # l'analyse vidéo est bien lancée
    page = client.get(f"/matches/{match.id}/statistiques?import=1")
    assert page.status_code == 200


def test_rejected_stats_files_keep_match_video_and_say_so(monkeypatch):
    ran = _no_video_analysis(monkeypatch)
    client = _client()
    opponent = f"Adv {uuid.uuid4().hex[:6]}"
    r = client.post("/matches",
                    data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": opponent, "video_url": ""},
                    files=[("video_file", ("match.mp4", tiny_mp4(43), "video/mp4")),
                           ("files", ("notes.pdf", b"%PDF-1.4", "application/pdf"))],
                    headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 400
    [match] = _matches(opponent)
    assert "statistiques" in r.text and "PDF" in r.text
    assert f"/matches/{match.id}/analysis/result" in r.text
    assert match.video_source == "upload"
    assert len(ran) == 1   # la vidéo est analysée malgré le refus des fichiers de stats


def test_invalid_stats_settings_create_nothing(monkeypatch):
    _no_video_analysis(monkeypatch)
    client = _client()
    opponent = f"Adv {uuid.uuid4().hex[:6]}"
    r = client.post("/matches",
                    data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": opponent, "video_url": "",
                          "longueur_terrain": "99"},
                    files=[("video_file", ("match.mp4", tiny_mp4(43), "video/mp4")),
                           ("files", ("stats.csv", CSV.encode(), "text/csv"))],
                    follow_redirects=False)
    assert r.status_code == 400
    assert _matches(opponent) == []


def test_video_alone_unchanged(monkeypatch):
    _no_video_analysis(monkeypatch)
    client = _client()
    opponent = f"Adv {uuid.uuid4().hex[:6]}"
    r = client.post("/matches", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": opponent,
                                      "video_url": ""},
                    files={"video_file": ("match.mp4", tiny_mp4(43), "video/mp4")}, follow_redirects=False)
    [match] = _matches(opponent)
    assert r.status_code == 303 and r.headers["location"] == f"/matches/{match.id}"


def test_form_explains_stats_files_go_with_the_video():
    client = _client()
    page = client.get("/matches/new").text
    assert "Fichier(s) de statistiques (avec ou sans vidéo)" in page
    assert "importe aussi ces fichiers dans le même match" in page


def test_rejected_stats_page_leads_to_the_created_match_not_to_resending_p2_724(monkeypatch):
    """P2-724 : la page de refus disait « Impossible de continuer … renvoie le formulaire » alors que le match et sa
    vidéo étaient DÉJÀ créés : renvoyer créait un second match (et renvoyait la vidéo). Elle mène au match créé."""
    _no_video_analysis(monkeypatch)
    client = _client()
    opponent = f"Adv {uuid.uuid4().hex[:6]}"
    r = client.post("/matches",
                    data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": opponent, "video_url": ""},
                    files=[("video_file", ("match.mp4", tiny_mp4(43), "video/mp4")),
                           ("files", ("stats.csv", b"periode,temps,equipe,joueur,action\n1,7:00,A,5,tir\n",
                                      "text/csv"))],
                    headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 400
    [match] = _matches(opponent)
    assert "Impossible de continuer" not in r.text
    assert "renvoie le formulaire" not in r.text and "Revenir au formulaire" not in r.text
    assert "Match créé" in r.text and "chrono" in r.text
    assert f'href="/matches/{match.id}/codage#importShort"' in r.text
    assert f'href="/matches/{match.id}/analysis/result"' in r.text
    assert 'id="importShort"' in client.get(f"/matches/{match.id}/codage").text


def test_ordinary_form_error_page_unchanged_p2_724():
    client = _client()
    r = client.post("/matches", data={"team_name": "", "opponent": "x", "video_url": ""},
                    headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code in (400, 422)
    assert "Impossible de continuer" in r.text and "Revenir au formulaire" in r.text


def test_time_column_setting_is_findable_on_the_new_analysis_form_p3_725():
    """P3-725 : le refus « choisir à l'import le sens de la colonne « Temps » » renvoyait vers un réglage caché dans un
    volet replié dont le titre ne citait pas la colonne Temps (durée, terrain, domicile / bonnet seulement)."""
    page = _client().get("/matches/new").text
    summary = page.split('<details id="statsSettings"><summary>', 1)[1].split("</summary>", 1)[0]
    assert "colonne « Temps »" in summary
    assert 'id="statsTimeColumn"' in page.split('<details id="statsSettings">', 1)[1].split("</details>", 1)[0]
