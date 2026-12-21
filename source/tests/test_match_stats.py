"""Codage statistique, moteur de statistiques et rapport (R8)."""
from types import SimpleNamespace as N

import numpy as np
import pytest

from analytics import events as ev
from analytics import spatial
from analytics.app_bridge import app_events_to_rows, validate_payload
from analytics.cli import generate_report
from analytics.pool import Pool, apply_h, fit_homography

CSV = """periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2
1,8:00,A,1,entree,,,,,
1,8:00,A,4,entree,,,,,
1,8:00,B,7,entree,,,,,
1,7:50,A,,possession,but,jeu_place,,,
1,7:30,A,4,tir,but,jeu_place,4,10,1
1,7:28,B,,possession,exclusion_obtenue,jeu_place,,,
1,7:10,A,5,exclusion,,,,,7
1,7:08,B,,possession,tir_rate,superiorite,,,
1,6:55,B,7,tir,arret,superiorite,6,8,
1,6:50,A,,possession,but,contre_attaque,,,
1,6:40,A,1,tir,but,contre_attaque,1.5,10,
1,6:00,A,4,sortie,,,,,
2,5:00,B,7,tir,hors_cadre,jeu_place,9,3,
2,4:00,B,7,tir,but,penalty,5,10,
2,3:00,A,3,perte,,,,,
2,2:00,B,9,interception,,,,,
"""


def stats():
    rows, err = ev.load_events(CSV)
    assert err == []
    return ev.compute(rows, Pool())


def test_team_statistics():
    S = stats()
    A, B = S["equipes"]["A"], S["equipes"]["B"]
    assert (A["buts"], A["tirs"], B["buts"], B["tirs"]) == (2, 2, 1, 3)
    assert B["sup_occasions"] == 1 and B["sup_buts"] == 0
    assert A["inf_pct_defendu"] == 100.0
    assert A["arrets"] == 1 and A["pct_arrets"] == 50.0
    assert A["contre_attaques_buts"] == 1
    assert A["duree_possession_moy"] == 22


def test_player_minutes_and_plus_minus():
    S = stats()
    p4 = S["joueuses"][("A", "4")]
    assert p4["minutes"] == pytest.approx(2.0)
    assert p4["plus_moins"] == 2
    assert S["joueuses"][("A", "1")]["plus_moins"] == 1
    assert S["joueuses"][("B", "7")]["excl_provoquees"] == 1


def test_invalid_lines_are_reported_not_counted():
    rows, err = ev.load_events(CSV + "1,9:99,C,1,tir,but,,,,\n1,1:00,A,1,but,,,,,\n")
    assert len(err) == 2 and len(rows) == 16


def test_shot_zones_and_homography():
    p = Pool()
    assert p.shot_zone(1, 10, "gauche") == "0-2 m"
    assert p.shot_zone(7, 2, "gauche") == "5-8 m aile"
    img = [(100, 600), (1180, 600), (900, 150), (300, 150), (640, 300)]
    import cv2
    H_true = cv2.getPerspectiveTransform(np.float32(img[:4]), np.float32([(0, 0), (25, 0), (25, 20), (0, 20)]))
    H, err = fit_homography(img, apply_h(H_true, img))
    assert err < 1e-6


def test_spatial_and_physics():
    fr = [dict(t=0, players=[dict(team="A", x=2, y=8), dict(team="A", x=4, y=12), dict(team="A", x=10, y=10),
                             dict(team="B", x=3, y=10), dict(team="B", x=0.5, y=10, gk=True)])]
    s = spatial.summarize_frames(fr, Pool(), {"A": "gauche", "B": "droite"})
    assert s["A"]["largeur"]["moy"] == pytest.approx(4) and s["A"]["sup_num_6m"] == 1.0
    pts = [(t * .2, 5 + 2.0 * t * .2, 10) for t in range(30)]
    r = spatial.track_physics({1: dict(team="A", points=pts)})[1]
    assert r["vitesse_max"] == pytest.approx(2.0, abs=.05) and r["sprints"] == 1


def test_report_renders_and_escapes():
    html, err = generate_report(CSV, team_names=("Granville", "<script>x</script>"))
    assert "Granville" in html and "2 – 1" in html and "<script>x</script>" not in html


def test_app_events_bridge():
    ctx = lambda p, ph="auto": N(perspective=p, phase_tag=ph)
    events = [N(event_type="goal", second=30, player=N(cap_number=5, name="A"), context_meta=ctx("for", "power_play"), note=""),
              N(event_type="shot_on_target", second=500, player=None, context_meta=ctx("against"), note=""),
              N(event_type="exclusion_earned", second=40, player=N(cap_number=9, name="B"), context_meta=ctx("for"), note=""),
              N(event_type="whistle", second=1, player=None, context_meta=ctx("for"), note="")]
    rows = app_events_to_rows(events)
    assert len(rows) == 3
    assert rows[0]["equipe"] == "A" and rows[0]["situation"] == "superiorite" and rows[0]["chrono"] == "7:30"
    assert rows[1]["equipe"] == "B" and rows[1]["periode"] == 2
    assert rows[2]["type"] == "exclusion" and rows[2]["equipe"] == "B" and rows[2]["joueur2"] == "9"


def test_payload_validation():
    text, parsed, errors, names = validate_payload({"events": [{"periode": 1, "chrono": "7:00", "equipe": "A", "type": "tir", "issue": "but"}],
                                                     "equipes": ["Granville", "Lille"]})
    assert len(parsed) == 1 and errors == [] and names == ["Granville", "Lille"]
    with pytest.raises(ValueError):
        validate_payload({"events": "x"})


# --- Routes ---------------------------------------------------------------

@pytest.fixture
def client():
    pytest.importorskip("fastapi")
    pytest.importorskip("sqlalchemy")
    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from starlette.middleware.sessions import SessionMiddleware
    from db import Base, get_db
    from models import Club, Match, Team, User
    from match_stats_routes import router

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-only")
    app.include_router(router)

    def database():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[get_db] = database

    @app.post("/test-login/{uid}")
    def login(uid: int, request: Request):
        request.session["user_id"] = uid
        return {}
    with Session(engine) as db:
        db.add_all([User(id=i, email=f"{i}@example.com", password_hash="unused") for i in (1, 2)])
        db.add(Club(id=1, owner_id=1, name="Club"))
        db.add(Team(id=1, owner_id=1, club_id=1, name="Granville"))
        db.add(Match(id=1, owner_id=1, team_id=1, opponent="Lille"))
        db.add(Match(id=2, owner_id=2, team_id=1, opponent="Privé"))
        db.add(Match(id=3, owner_id=1, team_id=1, opponent="Nice", video_source="youtube",
                     video_url="https://www.youtube.com/live/abcDEF12345"))
        db.commit()
    c = TestClient(app)
    c.post("/test-login/1")
    yield c
    engine.dispose()


def test_coding_roundtrip_and_report(client):
    page = client.get("/matches/1/codage")
    assert page.status_code == 200 and "Granville" in page.text and "const MID=1;" in page.text and "/api/matches/" in page.text
    rows, _ = ev.load_events(CSV)
    body = {"events": [dict(r, chrono=f"{int(r['chrono']//60)}:{int(r['chrono']%60):02d}") for r in rows],
            "equipes": ["Granville", "Lille"], "revision": 0}
    r = client.post("/api/matches/1/codage", json=body)
    assert r.status_code == 200 and r.json()["evenements"] == 16 and r.json()["revision"] == 1
    assert client.post("/api/matches/1/codage", json=body).status_code == 409          # révision périmée
    got = client.get("/api/matches/1/codage").json()
    assert len(got["events"]) == 16 and got["equipes"] == ["Granville", "Lille"]
    rep = client.get("/matches/1/statistiques")
    assert rep.status_code == 200 and "2 – 1" in rep.text and "Retour au match" in rep.text
    csv = client.get("/matches/1/statistiques.csv")
    assert csv.status_code == 200 and "periode,chrono" in csv.text
    players = client.get("/matches/1/statistiques_joueuses.csv")
    assert players.status_code == 200 and players.text.lstrip("\ufeff").startswith("equipe,joueuse,minutes")
    assert "Granville," in players.text and "Tableur joueuses" in rep.text
    teams = client.get("/matches/1/statistiques_equipes.csv")
    assert teams.status_code == 200 and "indicateur,Granville,Lille" in teams.text and "\nButs,2,1\n" in teams.text
    periods = client.get("/matches/1/statistiques_periodes.csv")
    assert periods.status_code == 200 and periods.text.lstrip("\ufeff").startswith("equipe,periode,buts")


def test_report_without_coding_uses_verified_events(client):
    r = client.get("/matches/1/statistiques")
    assert r.status_code == 200 and "Aucun codage statistique" in r.text


def test_ownership_and_validation(client):
    assert client.get("/matches/2/codage").status_code == 404
    assert client.get("/matches/2/statistiques").status_code == 404
    assert client.get("/matches/2/statistiques_joueuses.csv").status_code == 404
    assert client.get("/matches/2/statistiques_equipes.csv").status_code == 404
    assert client.get("/matches/2/statistiques_periodes.csv").status_code == 404
    assert client.post("/api/matches/2/codage", json={"events": []}).status_code == 404
    assert client.post("/api/matches/1/codage", json={"events": "nope"}).status_code == 400


# --- R9 : familles complémentaires -----------------------------------------

EXTRA = CSV + """1,7:45,A,4,passe,reussie,,,,1
1,7:42,A,1,passe,reussie,,,,4
1,7:40,A,4,passe,ratee,,,,
1,7:20,B,7,duel,gagne,,,,
1,7:19,A,3,duel,perdu,,,,
1,7:00,B,1,relance,reussie,,,,
1,6:59,A,6,faute,,,,,
"""


def test_passes_duels_relances_and_coverage():
    from analytics.advanced import coverage
    rows, err = ev.load_events(EXTRA)
    assert err == []
    S = ev.compute(rows, Pool())
    A, B = S["equipes"]["A"], S["equipes"]["B"]
    assert (A["passes"]["passes"], A["passes"]["reussies"]) == (3, 2)
    assert dict(A["passes"]["reseau"]) == {("4", "1"): 1, ("1", "4"): 1}
    assert B["discipline"]["duels_gagnes"] == 1 and A["discipline"]["pct_duels"] == 0
    assert B["discipline"]["relances_reussies"] == 1 and A["discipline"]["fautes"] == 1
    assert S["joueuses"][("A", "1")]["passes_recues"] == 1
    assert A["par_periode"][1]["buts"] == 2 and B["par_periode"][2]["buts"] == 1
    cov = {r["famille"]: r["statut"] for r in coverage(rows)}
    # P1-304 : passes codées pour A seulement -> « – » chez B (P1-299) -> famille « Partiel » ; « Mesuré » une fois B codée.
    assert cov["Passes, réussite, réseau"] == "Partiel" and cov["Distances, vitesses, charge"] == "Non mesuré"
    rows_b, _ = ev.load_events(EXTRA + "1,0:30,B,7,passe,reussie,,,,1\n")
    assert {r["famille"]: r["statut"] for r in coverage(rows_b)}["Passes, réussite, réseau"] == "Mesuré"
    rows2, err2 = ev.load_events(CSV + "1,1:00,A,4,passe,peut-etre,,,,\n")
    assert len(err2) == 1


def test_transitions_after_turnover():
    from analytics.advanced import transitions
    csv = ("periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2\n"
           "1,8:00,A,,possession,perte,jeu_place,,,\n1,7:40,B,,possession,but,contre_attaque,,,\n"
           "1,7:30,B,5,tir,but,contre_attaque,2,10,\n")
    rows, _ = ev.load_events(csv)
    t = transitions(rows, "A")
    assert t["possessions_adverses_apres_perte"] == 1 and t["buts_encaisses_apres_perte"] == 1
    assert t["buts_encaisses_contre_attaque"] == 1


def test_shot_alternatives_and_3d():
    from analytics.shot_context import iso_svg, snapshots
    pool = Pool()
    shot = dict(type="tir", equipe="A", joueur="4", issue="arret", situation="jeu_place", x=7.0, y=10.0,
                periode=1, chrono=400.0, video_s=10.0)
    frame = dict(t=10.1, players=[dict(team="A", x=18.0, y=10.0), dict(team="A", x=22.5, y=7.0),
                                  dict(team="B", x=19.0, y=11.0), dict(team="B", x=24.4, y=10.0, gk=True)])
    snaps = snapshots([shot], [frame], pool, {"A": "droite", "B": "gauche"})
    assert len(snaps) == 1 and len(snaps[0]["options"]) == 1
    assert "<svg" in iso_svg(snaps[0], pool)
    shot_far = dict(shot, x=15.0)            # codage incohérent avec le suivi -> écarté
    assert snapshots([shot_far], [frame], pool, {"A": "droite"}) == []


# --- Import de fichiers de stats (agent P0-1) --------------------------------

from analytics.app_bridge import merge_csv_files  # noqa: E402

P1_CSV = "periode;chrono;equipe;joueur;type;issue;situation\n1;7:30;A;4;tir;but;jeu_place\n1;6:55;B;7;tir;volant;\n"
P2_CSV = "periode,chrono,equipe,joueur,type,issue,situation\n2,5:00,B,7,tir,but,penalty\n1,7:30,A,4,tir,but,jeu_place\n"


def test_merge_multiple_csv_files_rejects_invalid_and_dedupes_across_files():
    text, parsed, errors, dup = merge_csv_files([("p1.csv", P1_CSV.encode()), ("p2.csv", P2_CSV.encode("cp1252"))])
    assert [(r["periode"], r["equipe"], r["issue"]) for r in parsed] == [(1, "A", "but"), (2, "B", "but")]
    assert dup == 1                                            # même tir exporté dans les deux fichiers
    assert len(errors) == 1 and errors[0].startswith("p1.csv, ligne 3") and "volant" in errors[0]
    assert "volant" not in text                                # une ligne invalide n'est jamais enregistrée
    S = ev.compute(parsed, Pool())
    assert S["equipes"]["A"]["buts"] == 1 and S["equipes"]["B"]["buts"] == 1


def test_merge_keeps_identical_rows_inside_one_file_and_reports_bad_headers():
    same = "periode,chrono,equipe,type\n1,8:00,A,entree\n1,8:00,A,entree\n"
    _, parsed, errors, dup = merge_csv_files([("a.csv", same), ("bad.csv", "foo,bar\n1,2\n")])
    assert len(parsed) == 2 and dup == 0
    assert errors == ["bad.csv : colonnes obligatoires absentes : periode, chrono, equipe, type"]
    with pytest.raises(ValueError):
        merge_csv_files([])


def test_default_category_follows_team_category():
    pytest.importorskip("fastapi")
    pytest.importorskip("sqlalchemy")
    from match_stats_routes import _default_category
    men = N(team=N(category="Men"))
    assert _default_category(men, None) == "hommes"
    assert _default_category(N(team=N(category="Women")), None) == "femmes"
    assert _default_category(men, N(category="femmes")) == "femmes"   # choix explicite du codage prioritaire


def test_import_csv_files_route_builds_report(client):
    files = [("files", ("p1.csv", P1_CSV.encode(), "text/csv")), ("files", ("p2.csv", P2_CSV.encode(), "text/csv"))]
    r = client.post("/matches/1/codage/import", files=files, data={"mode": "remplacer"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/matches/1/statistiques?import=1"
    rep = client.get(r.headers["location"])
    assert rep.status_code == 200 and "1 – 1" in rep.text
    assert "2 événements retenus" in rep.text and "1 doublon entre fichiers ignoré" in rep.text and "volant" in rep.text
    got = client.get("/api/matches/1/codage").json()
    assert len(got["events"]) == 2
    # Ajout : un nouveau but fusionné au codage existant, sans doubler les anciens.
    more = "periode,chrono,equipe,joueur,type,issue,situation\n3,4:00,A,9,tir,but,\n2,05:00,b,7,tir,but,penalty\n"
    r = client.post("/matches/1/codage/import", files=[("files", ("p3.csv", more.encode(), "text/csv"))],
                    data={"mode": "ajouter"}, headers={"accept": "application/json"})
    assert r.status_code == 200 and r.json()["evenements"] == 3 and r.json()["doublons"] == 1


def test_import_route_validation_and_ownership(client):
    bad = [("files", ("x.csv", b"foo,bar\n1,2\n", "text/csv"))]
    assert client.post("/matches/1/codage/import", files=bad).status_code == 400
    exe = [("files", ("x.exe", b"periode,chrono,equipe,type\n", "application/octet-stream"))]
    assert client.post("/matches/1/codage/import", files=exe).status_code == 400
    ok = [("files", ("p1.csv", P1_CSV.encode(), "text/csv"))]
    assert client.post("/matches/2/codage/import", files=ok).status_code == 404
    page = client.get("/matches/1/codage")
    assert 'action="/matches/1/codage/import"' in page.text and 'multiple' in page.text


def test_import_reports_partial_overlaps_between_files(client):
    a = "periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n"
    b = "periode,chrono,equipe,joueur,type,issue\n1,07:00,A,9,tir,but\n"
    files = [("files", ("a.csv", a.encode(), "text/csv")), ("files", ("b.csv", b.encode(), "text/csv"))]
    r = client.post("/matches/1/codage/import", files=files, data={"mode": "remplacer"},
                    headers={"accept": "application/json"})
    assert r.status_code == 200 and r.json()["evenements"] == 2 and len(r.json()["conflits"]) == 1
    r = client.post("/matches/1/codage/import", files=files, data={"mode": "remplacer"}, follow_redirects=False)
    rep = client.get(r.headers["location"]).text
    assert "1 recouvrement entre fichiers à vérifier" in rep and "b.csv, ligne 2" in rep


def test_import_accepts_excel_workbook_mixed_with_csv(client):
    import io
    import zipfile
    m = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    cells = lambda r, vals: f'<row r="{r}">' + "".join(
        f'<c r="{chr(65 + i)}{r}" t="inlineStr"><is><t>{v}</t></is></c>' for i, v in enumerate(vals)) + "</row>"
    sheet = (f'<worksheet {m}><sheetData>' + cells(1, ["periode", "chrono", "equipe", "joueur", "type", "issue"])
             + cells(2, ["2", "06:00", "A", "4", "tir", "but"]) + "</sheetData></worksheet>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    csv_q1 = "periode,chrono,equipe,joueur,type,issue\n1,07:00,B,7,tir,but\n"
    files = [("files", ("q2.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
             ("files", ("q1.csv", csv_q1.encode(), "text/csv"))]
    r = client.post("/matches/1/codage/import", files=files, data={"mode": "remplacer"},
                    headers={"accept": "application/json"})
    assert r.status_code == 200 and r.json()["evenements"] == 2 and r.json()["erreurs"] == []


def test_import_accepts_sportscode_timeline_xml(client):
    # P2-65 : timeline XML d'un outil de découpage vidéo, avec groupes Period/Clock ; .xml accepté par la route.
    xml = (b'<?xml version="1.0"?><file><ALL_INSTANCES>'
           b'<instance><ID>1</ID><start>61.2</start><end>66</end><code>Shot</code>'
           b'<label><group>Period</group><text>1</text></label><label><group>Clock</group><text>6:30</text></label>'
           b'<label><group>Team</group><text>A</text></label><label><group>Player</group><text>4</text></label>'
           b'<label><group>Result</group><text>Goal</text></label></instance>'
           b'</ALL_INSTANCES></file>')
    r = client.post("/matches/1/codage/import", files=[("files", ("match.xml", xml, "application/xml"))],
                    data={"mode": "remplacer"}, headers={"accept": "application/json"})
    assert r.status_code == 200 and r.json()["evenements"] == 1 and r.json()["erreurs"] == []
    got = client.get("/api/matches/1/codage").json()["events"]
    assert got[0]["type"] == "tir" and got[0]["issue"] == "but" and float(got[0]["video_s"]) == 61.2
    assert 'accept=".csv,.tsv,.txt,.xlsx,.xml' in client.get("/matches/1/codage").text


def test_import_accepts_json_event_list(client):
    # P2-140 : export JSON (liste d'objets) accepté par la route et lu comme un CSV.
    raw = b'{"events": [{"period": 1, "clock": "6:30", "team": "A", "player": 4, "type": "Shot", "result": "Goal"}]}'
    r = client.post("/matches/1/codage/import", files=[("files", ("match.json", raw, "application/json"))],
                    data={"mode": "remplacer"}, headers={"accept": "application/json"})
    assert r.status_code == 200 and r.json()["evenements"] == 1 and r.json()["erreurs"] == []
    got = client.get("/api/matches/1/codage").json()["events"]
    assert got[0]["type"] == "tir" and got[0]["issue"] == "but"
    assert '.xml,.json' in client.get("/matches/1/codage").text


def test_import_video_timed_file_reads_clock_on_scoreboard(client, monkeypatch):
    # P2-66 : fichier daté par le seul temps vidéo -> période/chrono lus au tableau par l'analyse vidéo.
    import match_stats_routes
    obs = [dict(second=100, period=2, clock_seconds=300, ocr_confidence=0.9),
           dict(second=104, period=2, clock_seconds=296, ocr_confidence=0.9)]
    monkeypatch.setattr(match_stats_routes, "_scoreboard_readings", lambda db, match: obs)
    text = "video_s,equipe,joueur,type,issue\n102,A,4,tir,but\n500,B,7,tir,but\n"
    r = client.post("/matches/1/codage/import", files=[("files", ("tl.csv", text.encode(), "text/csv"))],
                    data={"mode": "remplacer"}, headers={"accept": "application/json"})
    assert r.status_code == 200 and r.json()["evenements"] == 1
    assert len(r.json()["erreurs"]) == 1 and "non lus au tableau" in r.json()["erreurs"][0]
    ev = client.get("/api/matches/1/codage").json()["events"][0]
    assert str(ev["periode"]) == "2" and ev["chrono"] in ("4:58", "04:58")


def test_import_maps_team_names_of_the_match_to_a_b(client):
    text = "periode,chrono,equipe,joueur,type,issue\n1,07:00,Granville,4,tir,but\n1,06:00,LILLE,7,tir,but\n"
    r = client.post("/matches/1/codage/import", files=[("files", ("export.csv", text.encode(), "text/csv"))],
                    data={"mode": "remplacer"}, headers={"accept": "application/json"})
    assert r.status_code == 200 and r.json()["evenements"] == 2 and r.json()["erreurs"] == []


def test_coding_page_uses_youtube_player_for_link_only_match(client):
    page = client.get("/matches/3/codage")
    assert page.status_code == 200
    assert 'data-youtube-id="abcDEF12345"' in page.text and "iframe_api" in page.text and 'id="ytNote"' in page.text
    plain = client.get("/matches/1/codage")
    assert 'data-youtube-id' not in plain.text and 'const YT_ID="";' in plain.text


def test_import_box_score_sheet_is_kept_apart_and_compared(client):
    sheet = "Team;Cap;Name;Goals;Shots\nGranville;5;Martin;2;4\nNice;4;Petit;1;3\n"
    r = client.post("/matches/3/codage/import", files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))],
                    data={"mode": "remplacer"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    rep = client.get(r.headers["location"]).text
    assert 'id="feuilleTotaux"' in rep and "Martin" in rep and "2 joueuses enregistrées" in rep
    assert client.get("/api/matches/3/codage").json()["events"] == []  # aucun événement daté inventé
    # Journal d'événements + feuille dans le même envoi : écarts signalés.
    log = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n"
    r = client.post("/matches/3/codage/import", headers={"accept": "application/json"},
                    files=[("files", ("log.csv", log.encode(), "text/csv")), ("files", ("feuille.csv", sheet.encode(), "text/csv"))])
    assert r.status_code == 200 and r.json()["evenements"] == 1
    rep = client.get("/matches/3/statistiques").text
    assert "Écarts avec le codage" in rep and "Granville #5 : 2 buts sur la feuille, 1 dans le codage." in rep



def test_import_box_score_add_mode_completes_existing_sheet(client):
    """P2-82 : « Ajouter » complète la feuille déjà importée (autre fichier, autres colonnes) au lieu de la remplacer."""
    goals = "Team;Cap;Name;Goals;Shots\nGranville;5;Martin;2;4\n"
    fouls = "Team;Cap;EF\nGranville;5;2\nGranville;5;9\n"
    r = client.post("/matches/3/codage/import", headers={"accept": "application/json"}, data={"mode": "remplacer"},
                    files=[("files", ("buts.csv", goals.encode(), "text/csv"))])
    assert r.status_code == 200, r.text
    r = client.post("/matches/3/codage/import", headers={"accept": "application/json"}, data={"mode": "ajouter"},
                    files=[("files", ("fautes.csv", fouls.encode(), "text/csv"))])
    assert r.status_code == 200 and r.json()["feuille_joueuses"] == 1
    assert any("déjà présente (fautes.csv)" in e for e in r.json()["erreurs"])  # doublon dans le même fichier : refusé
    rep = client.get("/matches/3/statistiques").text
    assert "Martin" in rep and "Excl. com." in rep and "Tirs" in rep
    # Une valeur différente pour la même colonne n'écrase rien.
    r = client.post("/matches/3/codage/import", headers={"accept": "application/json"}, data={"mode": "ajouter"},
                    files=[("files", ("autre.csv", "Team;Cap;Goals\nGranville;5;3\n".encode(), "text/csv"))])
    assert r.status_code == 200 and any("valeurs différentes" in e for e in r.json()["erreurs"])

def test_import_workbook_reads_every_sheet(client):
    """P1-48 : classeur « une feuille par période » + feuille de totaux : rien n'est perdu après la 1re feuille."""
    from tests.test_analytics_xlsx_sheets import _workbook
    head = ["periode", "chrono", "equipe", "joueur", "type", "issue"]
    raw = _workbook([("Q1", [head, [1, "7:00", "A", 5, "tir", "but"]]),
                     ("Q2", [head, [2, "6:00", "B", 4, "tir", "but"], [2, "2:00", "A", 5, "tir", "but"]]),
                     ("Totaux", [["Team", "Cap", "Name", "Goals", "Shots"], ["Granville", 5, "Martin", 2, 4]])])
    r = client.post("/matches/3/codage/import", headers={"accept": "application/json"}, data={"mode": "remplacer"},
                    files=[("files", ("match.xlsx", raw, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))])
    assert r.status_code == 200, r.text
    assert r.json()["evenements"] == 3
    assert len(client.get("/api/matches/3/codage").json()["events"]) == 3
    rep = client.get("/matches/3/statistiques").text
    assert 'id="feuilleTotaux"' in rep and "Martin" in rep


def test_several_youtube_links_for_one_match(client):
    """P2-15 : une vidéo YouTube par période, chronologie concaténée calée sur les durées du lecteur."""
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://www.youtube.com/watch?v=BBBBBBBBBBB\n"
    assert client.post("/matches/3/youtube/parts", data={"links": "https://example.com/v.mp4"}).status_code == 400
    assert client.post("/matches/2/youtube/parts", data={"links": links}).status_code == 404
    r = client.post("/matches/3/youtube/parts", data={"links": links}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/matches/3/codage"
    page = client.get("/matches/3/codage").text
    assert 'data-youtube-id="AAAAAAAAAAA"' in page and 'id="ytParts"' in page and "Partie 2" in page
    # P1-124 : un brouillon local non enregistré fait sur une AUTRE liste de parties n'est pas proposé à la restauration.
    assert 'const PARTS_SIG="AAAAAAAAAAA,BBBBBBBBBBB";' in page and "(s.parts||'')===PARTS_SIG" in page
    # Sans durée relevée de la partie 1, la partie 2 n'est pas calée : rien n'est deviné. P1-317 : la ligne (datée par
    # période / chrono) est gardée SANS instant vidéo et signalée, au lieu d'être rejetée avec son but.
    csv_text = "periode,chrono,equipe,joueur,type,issue,video_s,partie\n3,4:00,A,9,tir,but,30,2\n1,7:00,A,4,tir,but,12,1\n"
    files = [("files", ("p.csv", csv_text.encode(), "text/csv"))]
    r = client.post("/matches/3/codage/import", files=files, headers={"accept": "application/json"})
    assert r.status_code == 200 and r.json()["evenements"] == 2 and not r.json()["erreurs"]
    assert any("partie 2" in c and "lien vidéo retiré" in c for c in r.json()["instants_video_retires"])
    got = {e["periode"]: e["video_s"] for e in client.get("/api/matches/3/codage").json()["events"]}
    assert got["3"] in (None, "") and float(got["1"]) == 12
    assert client.post("/api/matches/3/youtube/parts/1/duration", json={"duration_s": 0}).status_code == 400
    assert client.post("/api/matches/3/youtube/parts/5/duration", json={"duration_s": 60}).status_code == 404
    d = client.post("/api/matches/3/youtube/parts/1/duration", json={"duration_s": 1500.5})
    assert d.status_code == 200 and d.json()["offsets"] == [0.0, 1500.5]
    r = client.post("/matches/3/codage/import", files=files, headers={"accept": "application/json"})
    assert r.status_code == 200 and r.json()["evenements"] == 2
    got = {e["periode"]: e["video_s"] for e in client.get("/api/matches/3/codage").json()["events"]}
    assert float(got["3"]) == 1530.5 and float(got["1"]) == 12
    # La durée relevée est conservée quand la liste est réenregistrée.
    client.post("/matches/3/youtube/parts", data={"links": links + "https://youtu.be/CCCCCCCCCCC"})
    assert client.post("/api/matches/3/youtube/parts/2/duration", json={"duration_s": 600}).json()["offsets"] == [0.0, 1500.5, 2100.5]


def test_youtube_parts_changed_after_coding_keep_instants_on_the_same_action(client):
    """P1-122 : vidéo ajoutée avant une partie déjà codée → instants recalés ; vidéo codée retirée → refus 409."""
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB\n"
    client.post("/matches/3/youtube/parts", data={"links": links})
    client.post("/api/matches/3/youtube/parts/1/duration", json={"duration_s": 600})
    csv_text = "periode,chrono,equipe,joueur,type,issue,video_s\n1,7:00,A,4,tir,but,12\n3,4:00,A,9,tir,but,650\n"
    r = client.post("/matches/3/codage/import", files=[("files", ("p.csv", csv_text.encode(), "text/csv"))],
                    headers={"accept": "application/json"})
    assert r.status_code == 200 and r.json()["evenements"] == 2
    rev = client.get("/api/matches/3/codage").json()["revision"]
    # Partie oubliée insérée entre A et B, durée inconnue : la place de B n'est plus calée → refus, rien changé.
    middle = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/CCCCCCCCCCC\nhttps://youtu.be/BBBBBBBBBBB\n"
    r = client.post("/matches/3/youtube/parts", data={"links": middle}, follow_redirects=False)
    assert r.status_code == 409 and "Rien n'a été modifié" in r.json()["detail"]
    assert {float(e["video_s"]) for e in client.get("/api/matches/3/codage").json()["events"]} == {12.0, 650.0}
    # Réordonné (B puis A) avec durées connues : chaque action garde sa vidéo et son instant local.
    client.post("/api/matches/3/youtube/parts/2/duration", json={"duration_s": 300})
    swapped = "https://youtu.be/BBBBBBBBBBB\nhttps://youtu.be/AAAAAAAAAAA\n"
    assert client.post("/matches/3/youtube/parts", data={"links": swapped}, follow_redirects=False).status_code == 303
    got = client.get("/api/matches/3/codage").json()
    assert sorted(float(e["video_s"]) for e in got["events"]) == [50.0, 312.0] and got["revision"] == rev + 1
    # Vidéo codée retirée : refus, puis force=1 vide ses instants (l'événement reste).
    assert client.post("/matches/3/youtube/parts", data={"links": "https://youtu.be/BBBBBBBBBBB\n"}).status_code == 409
    r = client.post("/matches/3/youtube/parts", data={"links": "https://youtu.be/BBBBBBBBBBB\n", "force": "1"},
                    follow_redirects=False)
    assert r.status_code == 303
    rows = client.get("/api/matches/3/codage").json()["events"]
    assert len(rows) == 2 and sum(e["video_s"] in ("", None) for e in rows) == 1


def test_new_analysis_from_stats_files_only(client):
    """P0-8 : nouvelle analyse depuis un ou plusieurs fichiers de stats, sans vidéo."""
    files = [("files", ("p1.csv", P1_CSV.encode(), "text/csv")), ("files", ("p2.csv", P2_CSV.encode(), "text/csv"))]
    form = {"team_id": "1", "opponent": "Toulouse", "competition": "Coupe"}
    r = client.post("/stats/import/new", files=files, data=form, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/statistiques?import=1")
    match_id = int(r.headers["location"].split("/")[2])
    rep = client.get(r.headers["location"])
    assert rep.status_code == 200 and "1 – 1" in rep.text
    assert len(client.get(f"/api/matches/{match_id}/codage").json()["events"]) == 2
    # Aucun événement valide : refus et aucun match vide laissé derrière.
    bad = [("files", ("x.csv", b"foo,bar\n1,2\n", "text/csv"))]
    assert client.post("/stats/import/new", files=bad, data=form).status_code == 400
    assert client.get(f"/matches/{match_id + 1}/codage").status_code == 404
    assert client.post("/stats/import/new", data=form).status_code == 400
    assert client.post("/stats/import/new", files=files, data={"team_id": "1", "opponent": " "}).status_code == 400


def test_video_at_with_infinite_instant_opens_the_start(client):
    """P1-120 : « t=inf » ne fait plus planter la redirection (500) : instant ramené au début."""
    r = client.get("/matches/1/video/at?t=inf", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/matches/1#t=0.0"


def test_new_analysis_page_offers_stats_files_import():
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "templates" / "match_new.html").read_text(encoding="utf-8")
    panel = html.split('id="statsFilesPanel"', 1)[1]
    assert 'name="files" multiple' in panel and 'formaction="/stats/import/new"' in panel and "formnovalidate" in panel


def test_video_links_open_the_right_youtube_part(client):
    """P2-17 : « revoir à t » sur un match en plusieurs liens YouTube ouvre la bonne partie au bon instant."""
    assert client.get("/matches/1/video/at?t=12", follow_redirects=False).headers["location"] == "/matches/1#t=12.0"
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB\n"
    client.post("/matches/3/youtube/parts", data={"links": links})
    # Durée de la partie 1 inconnue : t est pris dans la partie 1 (aucune partie suivante n'est devinée).
    assert client.get("/matches/3/video/at?t=30", follow_redirects=False).headers["location"] == "https://youtu.be/AAAAAAAAAAA?t=30s"
    client.post("/api/matches/3/youtube/parts/1/duration", json={"duration_s": 600})
    r = client.get("/matches/3/video/at?t=650", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "https://youtu.be/BBBBBBBBBBB?t=50s"
    r = client.get("/matches/3/video/at?t=10", follow_redirects=False)
    assert r.headers["location"] == "https://youtu.be/AAAAAAAAAAA?t=10s"
    client.post("/api/matches/3/youtube/parts/2/duration", json={"duration_s": 300})
    assert client.get("/matches/3/video/at?t=5000", follow_redirects=False).status_code == 404   # au-delà de la fin
    assert client.get("/matches/2/video/at?t=1").status_code == 404
    body = {"events": [{"periode": 1, "chrono": "7:00", "equipe": "A", "joueur": "4", "type": "tir", "issue": "but",
                        "video_s": "650"}], "equipes": ["Granville", "Nice"], "revision": 0}
    assert client.post("/api/matches/3/codage", json=body).status_code == 200
    assert 'href="/matches/3/video/at?t=650"' in client.get("/matches/3/statistiques").text


def test_period_length_setting_saved_and_used_in_report(client):
    """P2-20 : jeunes 4 x 7 min — durée enregistrée avec le codage, reprise par le rapport et la page."""
    body = {"events": [{"periode": "1", "chrono": "7:00", "equipe": "A", "joueur": "5", "type": "entree"},
                       {"periode": "2", "chrono": "6:30", "equipe": "A", "joueur": "5", "type": "tir", "issue": "but"}],
            "equipes": ["Granville", "Lille"], "duree_periode": "7", "duree_prolongation": "3", "revision": 0}
    r = client.post("/api/matches/1/codage", json=body)
    assert r.status_code == 200
    got = client.get("/api/matches/1/codage").json()
    assert got["duree_periode"] == 7 and got["duree_prolongation"] == 3
    page = client.get("/matches/1/codage")
    assert 'value="7:00"' in page.text and '<option value="7" selected>' in page.text
    rep = client.get("/matches/1/statistiques")
    assert rep.status_code == 200 and "Périodes de 7:00, prolongations de 3:00" in rep.text
    bad = dict(body, duree_periode="40", revision=1)
    assert client.post("/api/matches/1/codage", json=bad).status_code == 400
    assert client.get("/api/matches/1/codage").json()["duree_periode"] == 7  # inchangé après refus


def test_pool_length_setting_saved_and_used_in_report(client):
    """P1-28 : longueur du terrain réglée par match (match masculin sur 25 m), reprise par le rapport et la page."""
    body = {"events": [{"periode": "1", "chrono": "7:00", "equipe": "A", "joueur": "4", "type": "tir", "issue": "but",
                        "x": "27", "y": "10"}],
            "equipes": ["Granville", "Lille"], "categorie": "hommes", "revision": 0}
    assert client.post("/api/matches/1/codage", json=body).status_code == 200
    # P1-888 : 25 m par défaut pour les hommes aussi depuis la saison 2025-2026 ; 30 m pour un match plus ancien.
    assert "Terrain de 25 × 20 m (défaut de la catégorie" in client.get("/matches/1/statistiques").text
    assert client.post("/matches/1/modifier", data={"opponent": "Lille", "match_date": "2024-11-16"},
                       follow_redirects=False).status_code == 303
    rep = client.get("/matches/1/statistiques").text
    assert "Terrain de 30 × 20 m (défaut de la catégorie" in rep and "hors du bassin 30×20" not in rep
    r = client.post("/api/matches/1/codage", json=dict(body, longueur_terrain="25", revision=1))
    assert r.status_code == 200
    assert client.get("/api/matches/1/codage").json()["longueur_terrain"] == 25.0
    assert 'id="poolLen"' in client.get("/matches/1/codage").text and 'value="25"' in client.get("/matches/1/codage").text
    rep = client.get("/matches/1/statistiques").text
    assert "Terrain de 25 × 20 m (longueur réglée pour ce match)" in rep and "hors du bassin 25×20" in rep
    assert client.post("/api/matches/1/codage", json=dict(body, longueur_terrain="45", revision=2)).status_code == 400
    assert client.get("/api/matches/1/codage").json()["longueur_terrain"] == 25.0   # inchangé après refus
    assert client.post("/api/matches/1/codage", json=dict(body, longueur_terrain="", revision=2)).status_code == 200
    assert client.get("/api/matches/1/codage").json()["longueur_terrain"] is None   # vide = retour au défaut


def test_new_analysis_from_stats_files_with_period_and_pool_settings(client):
    """P1-30 : durée de période et longueur du terrain choisies à la création, appliquées dès l'import."""
    csv_text = "periode,chrono,equipe,joueur,type,issue,situation\n1,6:30,A,4,tir,but,jeu_place\n"
    files = [("files", ("m.csv", csv_text.encode(), "text/csv"))]
    form = {"team_id": "1", "opponent": "Toulouse", "duree_periode": "7", "longueur_terrain": "25"}
    r = client.post("/stats/import/new", files=files, data=form, follow_redirects=False)
    assert r.status_code == 303
    match_id = int(r.headers["location"].split("/")[2])
    got = client.get(f"/api/matches/{match_id}/codage").json()
    assert got["duree_periode"] == 7 and got["longueur_terrain"] == 25.0 and len(got["events"]) == 1
    assert "Terrain de 25 × 20 m (longueur réglée pour ce match)" in client.get(f"/matches/{match_id}/statistiques").text
    # Chrono 6:30 hors d'une période de 6 min : aucune ligne valide → refus, aucun match ni réglage laissé.
    assert client.post("/stats/import/new", files=files, data=dict(form, duree_periode="6")).status_code == 400
    assert client.get(f"/matches/{match_id + 1}/codage").status_code == 404
    # Réglage invalide : refusé avant toute création.
    assert client.post("/stats/import/new", files=files, data=dict(form, longueur_terrain="40")).status_code == 400
    assert client.get(f"/matches/{match_id + 1}/codage").status_code == 404
    html = (__import__("pathlib").Path(__file__).resolve().parents[1] / "templates" / "match_new.html").read_text(encoding="utf-8")
    panel = html.split('id="statsFilesPanel"', 1)[1]
    assert 'name="duree_periode"' in panel and 'name="longueur_terrain"' in panel


def test_import_accepts_tsv_extension(client):
    """P1-51 : un fichier .tsv (proposé par les formulaires) n'est plus refusé par le serveur."""
    tsv = "periode\tchrono\tequipe\tjoueur\ttype\tissue\n1\t7:00\tA\t5\ttir\tbut\n"
    r = client.post("/matches/3/codage/import", headers={"accept": "application/json"}, data={"mode": "remplacer"},
                    files=[("files", ("match.tsv", tsv.encode(), "text/tab-separated-values"))])
    assert r.status_code == 200, r.text
    assert r.json()["evenements"] == 1
    bad = client.post("/matches/3/codage/import", headers={"accept": "application/json"},
                      files=[("files", ("match.pdf", b"x", "application/pdf"))])
    assert bad.status_code == 400
    # P2-110 : PDF (feuille officielle) refusé avec la marche à suivre, pas un refus sec.
    assert "PDF ne sont pas lus" in bad.json()["detail"] and ".xlsx ou CSV" in bad.json()["detail"]


def test_coding_page_import_uses_server_import(client):
    """P1-52 : le bouton « Importer » de la page de codage passe par l'import serveur (Excel, validation)."""
    page = client.get("/matches/3/codage").text
    assert "'/matches/'+MID+'/codage/import'" in page
    assert 'id="imp" accept=".csv,.tsv,.txt,.xlsx' in page and "fs.forEach(f=>fd.append('files',f))" in page
    assert "split(sep)" not in page


def test_import_old_excel_explains_how_to_convert(client):
    """P2-55 : un .xls / .ods est refusé avec la marche à suivre (enregistrer en .xlsx ou CSV)."""
    for name in ("match.xls", "match.ods"):
        r = client.post("/matches/3/codage/import", headers={"accept": "application/json"},
                        files=[("files", (name, b"\xd0\xcf\x11\xe0", "application/octet-stream"))])
        assert r.status_code == 400 and ".xlsx" in r.text and "CSV" in r.text


def test_import_flags_score_column_mismatch(client):
    """P1-53 : la colonne score d'un export contrôle les buts codés, affichée à part des recouvrements."""
    text = "periode,chrono,equipe,joueur,type,issue,score\n1,7:00,A,5,tir,but,1-0\n1,4:00,A,4,tir,but,3-0\n"
    files = [("files", ("m.csv", text.encode(), "text/csv"))]
    r = client.post("/matches/1/codage/import", files=files, data={"mode": "remplacer"},
                    headers={"accept": "application/json"})
    assert r.status_code == 200 and r.json()["evenements"] == 2
    assert len(r.json()["ecarts_score"]) == 1 and not r.json()["conflits"]
    r = client.post("/matches/1/codage/import", files=files, data={"mode": "remplacer"}, follow_redirects=False)
    rep = client.get(r.headers["location"]).text
    assert 'id="scoreColumnChecks"' in rep and "« 3-0 »" in rep and "entre fichiers à vérifier</b>" not in rep


def test_import_lists_columns_it_does_not_read(client):
    """P2-103 : une colonne dont aucune statistique n'est tirée est listée à part (ni erreur ni recouvrement)."""
    # « Zone » est lue depuis P2-231 (zone de tir codée) : « Arbitre » sert d'exemple de colonne sans statistique.
    text = "periode,chrono,equipe,joueur,type,issue,Match ID,Arbitre\n1,7:00,A,5,tir,but,12,Dupont\n"
    files = [("files", ("m.csv", text.encode(), "text/csv"))]
    r = client.post("/matches/1/codage/import", files=files, data={"mode": "remplacer"},
                    headers={"accept": "application/json"})
    assert r.status_code == 200 and r.json()["evenements"] == 1 and not r.json()["conflits"]
    assert len(r.json()["colonnes_non_lues"]) == 1 and "« Match ID »" in r.json()["colonnes_non_lues"][0]
    r = client.post("/matches/1/codage/import", files=files, data={"mode": "remplacer"}, follow_redirects=False)
    rep = client.get(r.headers["location"]).text
    assert 'id="ignoredColumns"' in rep and "« Arbitre »" in rep and "0 ligne ou fichier rejeté" in rep


def test_box_score_import_lists_columns_it_does_not_read(client):
    """P2-108 : feuille de totaux — colonnes sans statistique (« TF », « Remarques ») listées, seule ou avec un journal."""
    sheet = "Team;Cap;Name;Goals;Shots;TF;Remarques\nGranville;5;Martin;2;4;1;ok\nNice;4;Petit;-;3;0;\n"
    r = client.post("/matches/3/codage/import", headers={"accept": "application/json"}, data={"mode": "remplacer"},
                    files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))])
    assert r.status_code == 200 and r.json()["feuille_joueuses"] == 2, r.text   # « - » = case vide (P1-145)
    assert len(r.json()["colonnes_non_lues"]) == 1 and "« TF », « Remarques »" in r.json()["colonnes_non_lues"][0]
    log = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n"
    files = [("files", ("log.csv", log.encode(), "text/csv")), ("files", ("feuille.csv", sheet.encode(), "text/csv"))]
    r = client.post("/matches/3/codage/import", files=files, data={"mode": "remplacer"}, follow_redirects=False)
    rep = client.get(r.headers["location"]).text
    assert 'id="ignoredColumns"' in rep and "« Remarques »" in rep


def test_scoreboard_readings_ignored_while_video_analysis_runs(monkeypatch):
    # P2-66 : pendant une analyse en cours (parties ajoutées), les lectures connues sont celles de l'ancienne vidéo.
    import match_stats_routes
    import video_action_routes
    import services.analysis_product as product
    match = N(id=7, video_path="m.mp4", video_url="")
    snap = {"automatic": {"observations": [dict(second=1, period=1, clock_seconds=400)]}}
    monkeypatch.setattr(product, "analysis_snapshot", lambda db, m: snap)
    monkeypatch.setattr(video_action_routes, "workflow_active", lambda db, mid: True)
    assert match_stats_routes._scoreboard_readings(None, match) == []
    monkeypatch.setattr(video_action_routes, "workflow_active", lambda db, mid: False)
    assert match_stats_routes._scoreboard_readings(None, match) == snap["automatic"]["observations"]
    assert match_stats_routes._scoreboard_readings(None, N(id=8, video_path="", video_url="")) == []


def test_report_without_coding_says_when_clock_is_read_on_scoreboard(client, monkeypatch):
    # P1-63 : bandeau du rapport sans codage — chrono lu au tableau pour les événements encadrés par des lectures.
    import match_stats_routes
    import services.event_evidence as evidence
    ctx = N(perspective="for", phase_tag="auto")
    goals = [N(event_type="goal", second=s, player=None, context_meta=ctx, note="") for s in (102, 900)]
    monkeypatch.setattr(evidence, "verified_events", lambda events: goals)
    obs = [dict(second=100, period=1, clock_seconds=420, ocr_confidence=0.9),
           dict(second=104, period=1, clock_seconds=416, ocr_confidence=0.9)]
    monkeypatch.setattr(match_stats_routes, "_scoreboard_readings", lambda db, match: obs)
    r = client.get("/matches/1/statistiques")
    assert r.status_code == 200 and "lus au tableau pour 1 événement sur 2" in r.text


def test_stats_report_checks_coded_clock_against_scoreboard(client, monkeypatch):
    # P1-64 : rapport /statistiques — période codée différente de celle lue au tableau à l'instant vidéo : signalée.
    import match_stats_routes
    obs = [dict(second=100, period=1, clock_seconds=420, ocr_confidence=0.9),
           dict(second=104, period=1, clock_seconds=416, ocr_confidence=0.9)]
    csv_text = "periode,chrono,equipe,joueur,type,issue,video_s\n2,6:58,A,4,tir,but,102\n"
    r = client.post("/matches/1/codage/import", files=[("files", ("c.csv", csv_text.encode(), "text/csv"))],
                    data={"mode": "remplacer"}, headers={"accept": "application/json"})
    assert r.status_code == 200
    monkeypatch.setattr(match_stats_routes, "_scoreboard_readings", lambda db, match: obs)
    page = client.get("/matches/1/statistiques").text
    assert 'id="clockBoardCheck"' in page and "P1 06:58" in page
    monkeypatch.setattr(match_stats_routes, "_scoreboard_readings", lambda db, match: [])
    assert 'id="clockBoardCheck"' not in client.get("/matches/1/statistiques").text


def test_coding_page_gets_scoreboard_readings_for_live_clock(client, monkeypatch):
    # P2-67 : la page de codage reçoit les lectures fiables du tableau (période/chrono lus à l'instant vidéo).
    import match_stats_routes
    assert "const BOARD=[];" in client.get("/matches/1/codage").text
    obs = [dict(second=100, period=1, clock_seconds=420, ocr_confidence=0.9),
           dict(second=50, period=1, clock_seconds=470, ocr_confidence=0.1),
           dict(second=104, period=1, clock_seconds=416, ocr_confidence=0.9, is_replay=True)]
    monkeypatch.setattr(match_stats_routes, "_scoreboard_readings", lambda db, match: obs)
    page = client.get("/matches/1/codage").text
    assert "const BOARD=[[100.0, 1, 420]];" in page and "function boardAt" in page


def test_stats_report_computes_the_analysis_snapshot_once_per_request(client, monkeypatch):
    # P3-5 : périodes, lectures du tableau, contrôle du score et du chrono lisent le même instantané d'analyse.
    import services.analysis_product as product
    real, calls = product.analysis_snapshot, []

    def counting(db, match):
        calls.append(match.id)
        return real(db, match)
    monkeypatch.setattr(product, "analysis_snapshot", counting)
    csv_text = "periode,chrono,equipe,joueur,type,issue,video_s\n1,07:00,A,4,tir,but,30\n"
    client.post("/matches/3/codage/import", files={"files": ("q1.csv", csv_text.encode(), "text/csv")},
                data={"mode": "remplacer"}, follow_redirects=False)
    calls.clear()
    r = client.get("/matches/3/statistiques")
    assert r.status_code == 200 and calls == [3]
    calls.clear()
    assert client.get("/matches/3/statistiques").status_code == 200 and calls == [3]   # nouvelle requête : recalculé


def test_snapshot_cache_is_dropped_after_a_write(monkeypatch):
    pytest.importorskip("sqlalchemy")
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    import services.analysis_product as product
    from db import Base
    from models import Club, Match, Team, User
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    calls = []
    monkeypatch.setattr(product, "analysis_snapshot", lambda db, m: calls.append(m.id) or {"n": len(calls)})
    with Session(engine) as db:
        db.add(User(id=1, email="a@example.com", password_hash="x"))
        db.add(Club(id=1, owner_id=1, name="C"))
        db.add(Team(id=1, owner_id=1, club_id=1, name="T"))
        db.add(Match(id=1, owner_id=1, team_id=1, opponent="O"))
        db.commit()
        match = db.get(Match, 1)
        assert product.cached_snapshot(db, match) == {"n": 1}
        assert product.cached_snapshot(db, match) == {"n": 1}            # même session, rien écrit : réutilisé
        match.opponent = "Autre"
        assert product.cached_snapshot(db, match) == {"n": 2}            # changement non écrit : recalculé
        db.commit()
        assert product.cached_snapshot(db, match) == {"n": 3}            # après commit : recalculé
        assert product.cached_snapshot(db, match) == {"n": 3}
    engine.dispose()


def test_import_drops_video_instant_beyond_known_youtube_duration_p1_225(client):
    """P1-225 : toutes les durées des liens relevées -> un instant au-delà de la fin est retiré et signalé."""
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB\n"
    client.post("/matches/3/youtube/parts", data={"links": links})
    client.post("/api/matches/3/youtube/parts/1/duration", json={"duration_s": 600})
    csv_text = "periode,chrono,equipe,joueur,type,issue,video_s\n1,7:00,A,4,tir,but,12\n2,6:00,B,7,tir,but,5000\n"
    files = [("files", ("p.csv", csv_text.encode(), "text/csv"))]
    # Durée de la partie 2 inconnue : rien n'est retiré.
    r = client.post("/matches/3/codage/import", files=files, headers={"accept": "application/json"})
    assert r.status_code == 200 and not r.json()["instants_video_retires"]
    client.post("/api/matches/3/youtube/parts/2/duration", json={"duration_s": 600})
    r = client.post("/matches/3/codage/import", files=files, headers={"accept": "application/json"})
    body = r.json()
    assert r.status_code == 200 and body["evenements"] == 2
    assert any("20:00" in c for c in body["instants_video_retires"])
    assert not any(c.startswith("instant vidéo") for c in body["conflits"])
    r = client.post("/matches/3/codage/import", files=files, follow_redirects=False)
    page = client.get(r.headers["location"]).text
    assert 'id="videoBeyondEnd"' in page and "lien vidéo retiré" in page
    got = {e["periode"]: e["video_s"] for e in client.get("/api/matches/3/codage").json()["events"]}
    assert float(got["1"]) == 12 and got["2"] in ("", None)


def test_box_score_total_row_gap_is_reported(client):
    """P1-285 : ligne « Total » de la feuille ≠ somme des lignes lues (ligne de joueuse rejetée) -> écart signalé."""
    sheet = "Team;Cap;Name;Goals;Shots\nGranville;5;Martin;2;4\nGranville;6;Roux;x;2\nGranville;Total;;3;6\nNice;4;Petit;1;3\n"
    r = client.post("/matches/3/codage/import", headers={"accept": "application/json"}, data={"mode": "remplacer"},
                    files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))])
    assert r.status_code == 200 and r.json()["feuille_joueuses"] == 2, r.text
    gaps = r.json()["ecarts_ligne_total"]
    assert len(gaps) == 1 and "buts 3 sur la ligne Total, 2 dans les lignes lues" in gaps[0], gaps
    r = client.post("/matches/3/codage/import", files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))],
                    data={"mode": "remplacer"}, follow_redirects=False)
    rep = client.get(r.headers["location"]).text
    assert 'id="boxTotalChecks"' in rep and "ligne Total" in rep
