"""P1-1533 : le même fichier de stats importé deux fois (« Q2.csv » + « Q2 copie.csv », ou réimporté en mode « Ajouter »).

Avant : la copie, au nom différent de la partie vidéo, n'était pas rattachée à la partie 2 : ses instants vidéo
différaient de ceux de Q2.csv, les doublons exacts n'étaient pas reconnus et chaque but de Q2 comptait deux fois
(3–2 au lieu de 2–1, constaté par la sonde du passage 573). Désormais un fichier dont TOUTES les actions (au moins 2) existent déjà avec
les mêmes valeurs, instants vidéo tous décalés d'un même écart, est ignoré entièrement et c'est dit. Une action
nouvelle, une valeur différente, une seule action ou des écarts différents : rien n'est retiré (P1-319). Fichiers au contenu identique mais période lue dans le nom (q1.csv / q2.csv) :
actions différentes, inchangé.
"""
import csv
import io
import os
import shutil
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import merge_csv_files

H = "periode,chrono,equipe,joueur,type,issue,video_s\n"
Q1 = H + "1,7:00,Granville,7,tir,but,5\n"
Q2 = H + "2,7:00,Lille,4,tir,but,7\n2,6:30,Granville,4,tir,but,11\n"
ALIASES = {"granville": "A", "lille": "B"}


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg requis")
def test_copy_of_part_journal_ignored_and_said(monkeypatch):
    from test_new_match_parts_stats_part_column_p2_1390 import _client, _clip, _coding
    client = _client(monkeypatch)
    opponent = f"Lille {uuid.uuid4().hex[:6]}"
    clips = {"Q1.mp4": _clip(20, "red"), "Q2.mp4": _clip(12, "blue")}
    journals = [("Q1.csv", Q1), ("Q2.csv", Q2), ("Q2 copie.csv", Q2)]
    r = client.post("/matches", data={"team_name": "Granville", "opponent": opponent},
                    files=[("video_file", (n, clips[n], "video/mp4")) for n in ("Q1.mp4", "Q2.mp4")]
                    + [("files", (n, t.encode(), "text/csv")) for n, t in journals], follow_redirects=False)
    assert r.status_code == 303, r.text
    _, csv_text = _coding(opponent)
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 3, csv_text  # avant : 5 lignes (les 2 buts de Q2 comptés deux fois)
    page = client.get(r.headers["location"]).text
    assert "Q2 copie.csv : mêmes actions que « Q2.csv »" in page
    assert "instants vidéo tous décalés de −0:20) : fichier déjà importé, ses 2 actions ignorées" in page


def _merge(files):
    conflicts = []
    text, parsed, errors, dups = merge_csv_files([(n, t.encode()) for n, t in files], conflicts=conflicts, aliases=ALIASES)
    return parsed, dups, conflicts


def test_reimport_with_other_video_times_dropped():
    shifted = H + "2,7:00,Lille,4,tir,but,97\n2,6:30,Granville,4,tir,but,101\n"  # mêmes actions, instants vidéo décalés
    parsed, dups, conflicts = _merge([("codage existant", Q1 + Q2[len(H):]), ("Q2 copie.csv", shifted)])
    assert len(parsed) == 3 and dups == 2
    assert any(c.startswith("Q2 copie.csv : mêmes actions que « codage existant »") for c in conflicts), conflicts
    assert not any("même instant que" in c for c in conflicts)  # plus de « recouvrement à vérifier » pour ces lignes


def test_one_new_action_keeps_the_file():
    more = H + "2,7:00,Lille,4,tir,but,97\n2,6:30,Granville,4,tir,but,101\n2,5:00,Lille,9,tir,but,120\n"
    parsed, dups, conflicts = _merge([("Q2.csv", Q2), ("Q2 bis.csv", more)])
    assert len(parsed) == 5  # inchangé : recouvrement partiel, signalé « à vérifier » comme avant
    assert not any("mêmes actions que" in c for c in conflicts)
    assert any("même instant que" in c for c in conflicts)


def test_single_action_or_uneven_shifts_kept():
    # une seule action à un autre instant (P1-319 : « à vérifier », gardée) ; écarts différents : pas un simple réimport
    parsed, _, conflicts = _merge([("a.csv", Q2), ("b.csv", H + "2,7:00,Lille,4,tir,but,50\n2,6:30,Granville,4,tir,but,11\n")])
    assert len(parsed) == 3 and not any("mêmes actions que" in c for c in conflicts)
    parsed, _, conflicts = _merge([("a.csv", Q2), ("b.csv", H + "2,7:00,Lille,4,tir,but,50\n2,6:30,Granville,4,tir,but,90\n")])
    assert len(parsed) == 4 and not any("mêmes actions que" in c for c in conflicts)


def test_same_content_period_in_name_kept():
    sheet = "chrono,equipe,joueur,type,issue\n7:00,Granville,7,tir,but\n"
    parsed, dups, conflicts = _merge([("q1.csv", sheet), ("q2.csv", sheet)])
    assert len(parsed) == 2 and dups == 0
    assert not any("mêmes actions que" in c for c in conflicts)
