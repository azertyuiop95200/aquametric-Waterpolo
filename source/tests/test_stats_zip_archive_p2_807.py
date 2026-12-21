"""P2-807 : archive .zip de fichiers de stats (dossier compressé, dossier complet exporté par AquaMetric) : ses fichiers
sont importés comme s'ils étaient choisis un par un ; ce qui n'est pas lu est dit, une archive abîmée est refusée."""
import html as H
import io
import os
import re
import uuid
import zipfile

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

HEAD = "chrono,equipe,joueur,type,issue\n"
Q = {q: (HEAD + f"7:00,A,{q + 1},tir,but\n6:00,B,{q + 2},tir,arret\n") for q in range(1, 5)}


def _zip(entries, **kw):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            z.writestr(name, data)
    return b.getvalue()


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient
    from main import app
    c = TestClient(app)
    c.post("/register", data={"name": "C", "email": f"p2807-{uuid.uuid4().hex[:10]}@example.com", "password": "password123"})
    return c


def _new(client, files, url="/stats/import/new", field="files", **data):
    return client.post(url, files=[(field, (n, d, "application/octet-stream")) for n, d in files],
                       data={"team_name": "Rouen", "category": "Women", "opponent": "Nice", **data}, follow_redirects=False)


def _mid(r):
    assert r.status_code == 303, r.text[:1500]
    return re.search(r"/matches/(\d+)", r.headers["location"]).group(1)


def _codage(client, mid):
    return client.get(f"/matches/{mid}/statistiques.csv").text


def test_zip_of_period_files_same_as_files_chosen_one_by_one(client):
    archive = _zip([("match/", ""), *((f"match/Q{q}.csv", Q[q]) for q in Q), ("__MACOSX/match/._Q1.csv", b"\x00\x05"),
                    ("match/.DS_Store", b"x"), ("match/affiche.pdf", b"%PDF"), ("match/LISEZMOI.txt", "bonjour")])
    r = _new(client, [("match.zip", archive)])
    page = H.unescape(client.get(r.headers["location"]).text)
    ref = _new(client, [(f"Q{q}.csv", Q[q].encode()) for q in Q])
    assert _codage(client, _mid(r)) == _codage(client, _mid(ref)) != ""
    assert "4 fichiers, 8 événements retenus, 0 ligne ou fichier rejeté" in page
    assert "match.zip : 2 fichiers non lus (pas des fichiers de stats) : affiche.pdf, LISEZMOI.txt" in page


def test_same_name_in_period_folders_keeps_the_folder_name(client):
    r = _new(client, [("m.zip", _zip([(f"Q{q}/stats.csv", f"periode,{HEAD}{q},7:00,A,{q + 1},tir,but\n") for q in Q]))])
    assert _codage(client, _mid(r)).count(",tir,but,") == 4
    pre = client.post("/stats/import/preview", files=[("files", ("m.zip", _zip([(f"Q{q}/stats.csv", Q[q]) for q in Q])))])
    assert pre.json()["fichiers_archives"] == {"m.zip": [f"Q{q} - stats.csv" for q in Q]}


def test_declared_period_of_a_file_inside_the_archive(client):
    box = lambda g: f"Equipe,Bonnet,Nom,Buts,Tirs\nRouen,4,Dupont,{g},{g + 1}\nNice,7,Durand,0,1\n"
    archive = _zip([(f"feuille_{q}.csv", box(q)) for q in Q])
    pre = client.post("/stats/import/preview", files=[("files", ("f.zip", archive))],
                      data={"team_name": "Rouen", "opponent": "Nice"}).json()
    assert pre["periode_a_preciser"] == [f"feuille_{q}.csv" for q in Q]
    r = _new(client, [("f.zip", archive)], periodes_fichiers=[f"feuille_{q}.csv={q}" for q in Q])
    assert "Rouen 71 % (10/14)" in H.unescape(client.get(f"/matches/{_mid(r)}/statistiques").text)


def test_full_export_of_a_match_reimported_without_double_count(client):
    mid = _mid(_new(client, [(f"Q{q}.csv", Q[q].encode()) for q in Q]))
    export = client.get(f"/matches/{mid}/analysis/export.zip")
    assert export.status_code == 200
    r = _new(client, [("dossier.zip", export.content)])
    assert _codage(client, _mid(r)) == _codage(client, mid)
    assert "dossier exporté par AquaMetric — lu : evenements_codes.csv" in H.unescape(client.get(r.headers["location"]).text)


@pytest.mark.parametrize("data,words", [
    (b"PK\x03\x04 abime", "archive .zip illisible"),
    (_zip([("match.mp4", b"x"), ("feuille.pdf", b"x")]), "aucun fichier de stats lisible dans cette archive (contient : match.mp4, feuille.pdf)"),
    (_zip([]), "(vide)"),
    (_zip([(f"f{i}.csv", HEAD) for i in range(13)]), "Trop de fichiers (max 12) : m.zip en contient 13"),
    (_zip([("[Content_Types].xml", "x"), ("xl/workbook.xml", "x")]), "renommé en .zip"),
])
def test_unusable_archives_explained_and_nothing_created(client, data, words):
    r = _new(client, [("m.zip", data)])
    assert r.status_code == 400 and words in H.unescape(r.text)


def test_size_announced_by_the_archive_is_not_trusted():
    from services import stats_archive

    class Up:
        filename, file = "m.zip", io.BytesIO(_zip([("a.csv", b"a" * 50_000)]))
    files, _, _ = stats_archive.expand([Up], {".csv"}, 12, 1000)
    assert len(files[0]._data) == 1001  # lecture arrêtée à la limite : l'import refuse ensuite « trop volumineux »


def test_zip_dropped_with_the_video_goes_to_statistics_only_if_it_holds_some(client):
    r = _new(client, [("m.zip", _zip([(f"Q{q}.csv", Q[q]) for q in Q]))], url="/matches", field="video_file")
    assert _codage(client, _mid(r)).count(",tir,") == 8
    r = _new(client, [("m.zip", _zip([("match.mp4", b"x")]))], url="/matches", field="video_file")
    assert r.status_code == 400 and "Format vidéo" in H.unescape(r.text)


def test_file_pickers_offer_zip():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "templates"
    for name in ("match_new.html", "match_coding.html", "analysis_result_clean_v2.html"):
        assert 'application/vnd.ms-excel,.zip"' in (root / name).read_text(encoding="utf-8")
