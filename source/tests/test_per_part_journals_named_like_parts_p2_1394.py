"""P2-1394 : nouvelle analyse avec Q1.mp4 + Q2.mp4 et UN JOURNAL PAR PARTIE (Q1.csv, Q2.csv) sans colonne « partie »,
video_s compté depuis le début de chaque fichier vidéo.

Avant : les instants de Q2.csv étaient lus comme instants de la vidéo assemblée — les actions de la partie 2 tombaient
dans la partie 1 (lien vidéo, tableau lu et contrôles au mauvais endroit), sans un mot. Désormais, quand le fichier de
stats porte EXACTEMENT le nom d'une partie vidéo et que ses instants ne tiennent que relatifs à cette partie, son début
est ajouté et c'est dit ; s'ils tiennent aussi comme instants absolus, rien n'est changé et c'est dit.
"""
import csv
import io
import os
import shutil
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import merge_csv_files

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg requis")

H = "periode,chrono,equipe,joueur,type,issue,video_s\n"
Q1 = H + "1,7:00,Granville,7,tir,but,5\n1,6:00,Granville,7,tir,arret,15\n"


def _post(client, clip, opponent, journals, lengths=(20, 12)):
    clips = {"Q1.mp4": clip(lengths[0], "red"), "Q2.mp4": clip(lengths[1], "blue")}
    return client.post("/matches", data={"team_name": "Granville", "opponent": opponent},
                       files=[("video_file", (n, clips[n], "video/mp4")) for n in ("Q2.mp4", "Q1.mp4")]
                       + [("files", (n, t.encode(), "text/csv")) for n, t in journals], follow_redirects=False)


@pytest.fixture
def env(monkeypatch):
    from test_new_match_parts_stats_part_column_p2_1390 import _client, _clip, _coding
    return _client(monkeypatch), _clip, _coding


def _video_s(csv_text):
    return sorted(round(float(r["video_s"])) for r in csv.DictReader(io.StringIO(csv_text)))


def test_journal_named_like_part_two_gets_its_offset(env):
    client, clip, coding = env
    opponent = f"Lille {uuid.uuid4().hex[:6]}"
    r = _post(client, clip, opponent, [("Q1.csv", Q1), ("Q2.csv", H + "2,7:00,Granville,4,tir,but,7\n"
                                                                     "2,6:30,Granville,4,tir,arret,11\n")])
    assert r.status_code == 303, r.text
    _, csv_text = coding(opponent)
    assert _video_s(csv_text) == [5, 15, 27, 31], csv_text  # avant : 5, 7, 11, 15 (partie 2 dans la partie 1)
    page = client.get(r.headers["location"]).text
    assert "relatifs à la partie vidéo 2 « Q2.mp4 »" in page


def test_absolute_instants_in_named_journal_unchanged(env):
    client, clip, coding = env
    opponent = f"Lille {uuid.uuid4().hex[:6]}"
    r = _post(client, clip, opponent, [("Q1.csv", Q1), ("Q2.csv", H + "2,7:00,Granville,4,tir,but,22\n"
                                                                     "2,6:30,Granville,4,tir,arret,29\n")])
    assert r.status_code == 303, r.text
    _, csv_text = coding(opponent)
    assert _video_s(csv_text) == [5, 15, 22, 29], csv_text
    assert "relatifs à la partie vidéo" not in client.get(r.headers["location"]).text


def test_ambiguous_instants_kept_and_said(env):
    client, clip, coding = env
    opponent = f"Lille {uuid.uuid4().hex[:6]}"
    # Q1 dure 10 s, Q2 30 s : 12 et 18 tiennent relatifs (≤ 30) comme absolus (dans 10–40)
    r = _post(client, clip, opponent, [("Q2.csv", H + "2,7:00,Granville,4,tir,but,12\n2,6:30,Granville,4,tir,arret,18\n")],
              lengths=(10, 30))
    assert r.status_code == 303, r.text
    _, csv_text = coding(opponent)
    assert _video_s(csv_text) == [12, 18], csv_text
    assert "OU à la vidéo assemblée" in client.get(r.headers["location"]).text


def test_pure_merge_requires_exact_part_name():
    spans = [("Q1.mp4", 0.0, 20.0), ("Q2.mp4", 20.0, 12.0)]
    rows = H + "2,7:00,A,4,tir,but,7\n"
    named = merge_csv_files([("q2.CSV", rows)], part_offsets=[0.0, 20.0], part_spans=spans)[0]
    assert _video_s(named) == [27]
    other = merge_csv_files([("journal_partie2.csv", rows)], part_offsets=[0.0, 20.0], part_spans=spans)[0]
    assert _video_s(other) == [7]  # nom différent : rien n'est deviné
    with_column = merge_csv_files([("Q2.csv", H.replace("\n", ",partie\n") + "2,7:00,A,4,tir,but,3,1\n")],
                                  part_offsets=[0.0, 20.0], part_spans=spans)[0]
    assert _video_s(with_column) == [3]  # colonne « partie » écrite : elle prime


def test_p2_1395_per_part_journal_named_otherwise_is_flagged_not_changed():
    spans = [("Q1.mp4", 0.0, 20.0), ("Q2.mp4", 20.0, 12.0)]
    q1 = H + "1,7:00,A,7,tir,but,5\n1,6:00,A,7,tir,arret,15\n"
    q2 = H + "2,7:00,A,4,tir,but,7\n2,6:30,A,4,tir,arret,11\n"
    conflicts = []
    text = merge_csv_files([("journal_partie1.csv", q1), ("journal_partie2.csv", q2)], conflicts=conflicts,
                           part_offsets=[0.0, 20.0], part_spans=spans)[0]
    assert _video_s(text) == [5, 7, 11, 15]  # rien n'est deviné
    said = [c for c in conflicts if c.startswith("journal_partie2.csv : périodes postérieures")]
    assert len(said) == 1 and "colonne « partie »" in said[0], conflicts
    # vidéo d'un seul fichier : pas de parties, pas de signalement (ordre des instants seul ne prouve rien ici)
    conflicts = []
    merge_csv_files([("journal_partie1.csv", q1), ("journal_partie2.csv", q2)], conflicts=conflicts)
    assert not any("postérieures" in c for c in conflicts)
    # instants cohérents (absolus) : rien
    conflicts = []
    merge_csv_files([("a.csv", q1), ("b.csv", H + "2,7:00,A,4,tir,but,25\n")], conflicts=conflicts,
                    part_offsets=[0.0, 20.0], part_spans=spans)
    assert not any("postérieures" in c for c in conflicts)


def test_after_assembly_manifest_names_used(env, monkeypatch):
    """Même journal importé depuis la page de codage APRÈS l'assemblage : noms des parties lus dans le manifeste."""
    from pathlib import Path

    import video_action_routes
    from analysis_product_routes import UPLOAD_DIR
    from db import SessionLocal
    from models import Match
    from services.video_parts import concat_parts
    client, clip, coding = env
    captured = {}
    monkeypatch.setattr(video_action_routes, "upload_parts_background",
                        lambda match_id, job_id, part_names, original_names, include_audio:
                        captured.update(m=match_id, p=part_names, n=original_names))
    opponent = f"Lille {uuid.uuid4().hex[:6]}"
    assert _post(client, clip, opponent, []).status_code == 303
    target = UPLOAD_DIR / f"assembled_p21394_{uuid.uuid4().hex[:6]}.mp4"
    concat_parts([UPLOAD_DIR / Path(p).name for p in captured["p"]], target, names=list(captured["n"]))
    with SessionLocal() as db:
        match = db.get(Match, captured["m"])
        match.video_path = target.name
        db.commit()
    r = client.post(f"/matches/{captured['m']}/codage/import", data={"mode": "remplacer"},
                    files=[("files", ("Q1.csv", Q1.encode(), "text/csv")),
                           ("files", ("Q2.csv", (H + "2,7:00,Granville,4,tir,but,7\n").encode(), "text/csv"))],
                    follow_redirects=False)
    assert r.status_code in (200, 303), r.text
    _, csv_text = coding(opponent)
    assert _video_s(csv_text) == [5, 15, 27], csv_text
