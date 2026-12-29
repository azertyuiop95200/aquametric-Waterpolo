"""P3-1952 (sonde du passage 635 : `sonde_deux_fichiers.py --chevauchement --sans-chrono --dater-fin --tableaux mt-ecart`) :
après « Dater les actions du journal au tableau », la section « Tableau d'équipes » disait encore « Non lu : tableau
d'équipes tiré du journal à temps vidéo non daté remplacé par le tableau importé (… une fois daté au tableau, ses actions
seront comparées à ce tableau) » : le journal est daté, plus rien n'est en attente. La note n'est gardée que tant que le
journal attend."""
from types import SimpleNamespace

import match_stats_routes as msr
from analytics import team_sheet as ts
from services import pending_video_journal as pvj

NOTE = (msr._JOURNAL_TEAM_NOTE + " (le journal reste gardé : une fois daté au tableau, ses actions seront comparées à ce "
        "tableau)")


def _db_with_sheet():
    sheet = ts.read_team_sheet("Statistique;A;B\nButs;3;1\nTirs;5;4\n")
    sheet["non_lus"] = [NOTE, "score par quart inconnu"]
    row = SimpleNamespace(sheet_json=ts.to_json(sheet))
    return SimpleNamespace(scalar=lambda *_a, **_k: row)


def test_note_retiree_quand_le_journal_est_date(monkeypatch):
    monkeypatch.setattr(pvj, "load", lambda *_a, **_k: None)
    sheet = msr._team_sheet(_db_with_sheet(), SimpleNamespace(id=1))
    assert sheet["non_lus"] == ["score par quart inconnu"], sheet["non_lus"]


def test_note_gardee_tant_que_le_journal_attend(monkeypatch):
    monkeypatch.setattr(pvj, "load", lambda *_a, **_k: {"files": [], "team_label": "x"})
    sheet = msr._team_sheet(_db_with_sheet(), SimpleNamespace(id=1))
    assert sheet["non_lus"][0] == NOTE, sheet["non_lus"]
