"""P2-726 : pré-lecture des fichiers de stats de « Nouvelle analyse » AVANT l'envoi.

Avant : un fichier à colonne « Temps » ambiguë (ou sans colonne équipe, ou « Home / Away ») n'était refusé qu'APRÈS
l'envoi ; le réglage qui le rendait lisible était dans un volet replié. Après : `POST /stats/import/precheck` dit QUEL
réglage ferait lire davantage de lignes — jamais sa valeur (aucune devinette) — et ne crée rien.
"""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from db import SessionLocal
from main import app
from models import Match
from services.stats_precheck import precheck_files

AMBIGUOUS_TIME = b"Period,Time,Team,Cap,Event,Outcome\n1,7:00,A,5,Shot,Goal\n1,6:12,B,3,Shot,Saved\n"
READABLE = b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,6:00,B,3,tir,arret\n"
NO_TEAM = b"periode,chrono,bonnet,type,issue\n1,7:00,5,tir,but\n"
HOME_AWAY = b"periode,chrono,equipe,bonnet,type,issue\n1,7:00,Home,5,tir,but\n1,6:00,Away,5,tir,but\n"
TIME_AND_NO_TEAM = b"Period,Time,Cap,Event,Outcome\n1,7:00,5,Shot,Goal\n"


def test_each_setting_is_flagged_only_when_it_makes_more_rows_readable():
    assert precheck_files([("t.csv", AMBIGUOUS_TIME)])["needs"] == ["colonne_temps"]
    assert precheck_files([("n.csv", NO_TEAM)])["needs"] == ["equipe_fichiers"]
    assert precheck_files([("h.csv", HOME_AWAY)])["needs"] == ["notre_equipe"]
    ok = precheck_files([("ok.csv", READABLE)])
    assert ok["needs"] == [] and ok["files"][0]["rows"] == 2


def test_two_settings_needed_together_are_both_flagged():
    out = precheck_files([("feuille.csv", TIME_AND_NO_TEAM)])  # « b.csv » : équipe lue dans le nom
    assert out["needs"] == ["equipe_fichiers", "colonne_temps"]   # ordre du volet du formulaire


def test_unreadable_file_flags_nothing_and_no_value_is_ever_proposed():
    out = precheck_files([("x.csv", b"nimporte quoi\n1,2\n"), ("t.csv", AMBIGUOUS_TIME)])
    assert out["files"][0] == {"name": "x.csv", "rows": 0, "needs": [], "unread": False}
    # seulement des noms de réglages et leurs libellés, aucune valeur (chrono / temps_ecoule / video_s) choisie
    assert set(out) == {"files", "needs", "labels"} and set(out["labels"]) == {"colonne_temps"}


def test_route_requires_login_creates_nothing_and_skips_videos():
    anon = TestClient(app)
    r = anon.post("/stats/import/precheck", files=[("files", ("t.csv", AMBIGUOUS_TIME, "text/csv"))],
                  follow_redirects=False)
    assert r.status_code in (303, 401) and "needs" not in r.text
    client = TestClient(app)
    email = f"p2726-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "Coach", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    opponent = f"Adv {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/precheck", data={"team_name": "Eq", "opponent": opponent},
                    files=[("files", ("t.csv", AMBIGUOUS_TIME, "text/csv")),
                           ("files", ("ok.csv", READABLE, "text/csv")),
                           ("files", ("match.mp4", os.urandom(512), "video/mp4"))])
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["needs"] == ["colonne_temps"]
    assert [f["name"] for f in data["files"]] == ["t.csv", "ok.csv"]
    assert data["files"][1]["rows"] == 2
    with SessionLocal() as db:
        assert list(db.scalars(select(Match).where(Match.opponent == opponent))) == []
    assert client.post("/stats/import/precheck", data={"opponent": opponent}).status_code == 400


def test_team_names_typed_in_the_form_are_used_for_the_team_column():
    named = b"periode,chrono,equipe,joueur,type,issue\n1,7:00,Granville,5,tir,but\n1,6:00,Rouen,3,tir,arret\n"
    assert precheck_files([("n.csv", named)], name_a="Granville", name_b="Rouen")["files"][0]["rows"] == 2


def test_new_analysis_form_loads_the_precheck_script():
    src = Path(__file__).resolve().parents[1]
    html = (src / "templates" / "match_new.html").read_text(encoding="utf-8")
    assert '/static/stats-precheck.js' in html
    js = (src / "static" / "stats-precheck.js").read_text(encoding="utf-8")
    assert "/stats/import/precheck" in js and 'data-precheck-details="statsSettings"' in html
    # le script ne choisit jamais de valeur à la place de l'utilisateur
    assert ".value =" not in js and ".selectedIndex" not in js


def _registered():
    client = TestClient(app)
    email = f"p2727-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "Coach", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    return client


def test_p2_727_existing_match_uses_its_team_names_and_stays_private():
    owner = _registered()
    opponent = f"Rouen{uuid.uuid4().hex[:4]}"
    r = owner.post("/stats/import/new", data={"team_name": "Granville", "opponent": opponent},
                   files=[("files", ("ok.csv", READABLE, "text/csv"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        [match] = list(db.scalars(select(Match).where(Match.opponent == opponent)))
    named = (f"periode,chrono,equipe,joueur,type,issue\n1,7:00,Granville,5,tir,but\n1,6:00,{opponent},3,tir,arret\n"
             ).encode()
    r = owner.post("/stats/import/precheck", data={"match_id": str(match.id)},
                   files=[("files", ("n.csv", named, "text/csv"))])
    assert r.status_code == 200, r.text
    assert r.json()["files"][0]["rows"] == 2   # noms du match reconnus dans la colonne équipe
    stranger = _registered()
    assert stranger.post("/stats/import/precheck", data={"match_id": str(match.id)},
                         files=[("files", ("n.csv", named, "text/csv"))]).status_code == 404
    assert owner.post("/stats/import/precheck", data={"match_id": str(2 ** 70)},
                      files=[("files", ("n.csv", named, "text/csv"))]).status_code == 404


def test_p2_727_existing_match_import_forms_load_the_precheck():
    src = Path(__file__).resolve().parents[1]
    for page, venue, time_id in (("match_coding.html", "venue", "timeColumn"),
                                 ("analysis_result_clean_v2.html", "venueSelect", "timeColumnSelect")):
        html = (src / "templates" / page).read_text(encoding="utf-8")
        assert "/static/stats-precheck.js" in html and "data-precheck-match=" in html, page
        assert f'data-precheck-venue="{venue}"' in html and f'data-precheck-time="{time_id}"' in html, page
        assert f'id="{venue}"' in html and f'id="{time_id}"' in html, page


def test_p2_727_result_page_loads_import_scripts_without_a_capture_in_progress():
    client = _registered()
    opponent = f"Adv{uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", data={"team_name": "Eq", "opponent": opponent},
                    files=[("files", ("ok.csv", READABLE, "text/csv"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        [match] = list(db.scalars(select(Match).where(Match.opponent == opponent)))
    html = client.get(f"/matches/{match.id}/analysis/result").text
    assert 'id="statsImportForm"' in html
    # avant : chargés seulement pendant une capture en cours -> cases « A / B inversées » absentes
    assert "/static/stats-swap-files.js" in html and "/static/stats-precheck.js" in html
