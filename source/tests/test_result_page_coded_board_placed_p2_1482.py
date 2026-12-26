"""P2-1482 : page résultat, tableau « Chronologie codée » d'une capture d'un lien (ou vidéo) + fichier de stats sans instant
vidéo : chaque ligne restait « — » dans la colonne vidéo alors que le tableau lu donnait sa période et son chrono (la
chronologie unifiée les situait déjà, P2-1479). Lien « ≈ ▶ » au premier instant où le tableau affiche la période et le
chrono codés, fenêtre écrite, « à vérifier » ; jamais d'après une analyse d'une ancienne vidéo ; rien sinon.
"""
from pathlib import Path

from jinja2 import Environment

from analysis_result_clean_v2 import _place_untimed_on_board
from analytics.app_bridge import coding_summary
from services.rating_labels import vclock

SRC = (Path(__file__).resolve().parents[1] / "templates" / "analysis_result_clean_v2.html").read_text(encoding="utf-8")
CSV = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
       "1,7:45,A,7,tir,but,\n"      # tableau à 7:45 vers 15 s
       "1,7:10,B,4,tir,arret,50\n"  # instant codé : gardé
       "2,6:00,B,5,tir,but,\n"      # Q2 jamais lue : rien
       "9,0:00,A,5,tir,but,\n")     # tir au but : jamais
OBS = [{"second": float(s), "period": 1, "clock_seconds": 480 - s, "ocr_confidence": .9} for s in range(0, 61, 4)]


def _summary(snapshot):
    summary = {**coding_summary(CSV, names={"A": "Granville", "B": "Lille"}), "names": {"A": "Granville", "B": "Lille"}}
    _place_untimed_on_board(summary, snapshot)
    return summary


def _render(summary):
    start = SRC.index("{% for e in stats_summary.timeline %}")
    block = SRC[start:SRC.index("{% endfor %}", start) + len("{% endfor %}")]
    return Environment().from_string(block).render(stats_summary=summary, has_video=True, vclock=vclock,
                                                   match=type("M", (), {"id": 3})(), video_prefix="")


def test_ligne_sans_instant_situee_d_apres_le_tableau():
    summary = _summary({"automatic": {"observations": OBS}})
    by_player = {e["joueur"]: e for e in summary["timeline"]}
    assert 14.0 <= by_player["7"]["board_s"]["second"] <= 16.0
    assert "board_s" not in by_player["4"] and "board_s" not in by_player["5"]
    assert all("board_s" not in e for e in summary["timeline"] if str(e["periode"]) in ("9", "TAB"))
    rows = _render(summary).split("<tr>")[1:]
    assert 'href="/matches/3#t=14' in rows[0] and "≈ ▶ 00:14" in rows[0] and "chrono lu au tableau" in rows[0]
    assert "▶ 00:50" in rows[1] and "≈" not in rows[1]
    assert all("≈" not in r for r in rows[2:])


def test_rien_d_apres_une_ancienne_video_ou_sans_analyse():
    for snapshot in ({"automatic": {"observations": OBS, "stale_source": True}}, {}, None):
        summary = _summary(snapshot)
        assert all("board_s" not in e for e in summary["timeline"])
        assert "≈" not in _render(summary)
