"""P3-2274 (lacune 667) : dernière vidéo du match (ou lien unique) capturée courte, arrêtée en P2 avec plus de chrono
restant que de lien non capturé : les périodes 3, 4 ne sont dans aucun lien du match (non filmées), seule la fin de P2
reste « pas encore mesurée ». Avant : « Périodes 3, 4 … pas encore mesurées … à coder une fois capturées »."""
from analytics import box_score
from analytics.app_bridge import _missing_after_video_end_note
from services.analysis_diagnostics import _later_beyond_links

CUT_TXT = "partie 2 du lien capturée seulement sur 0:28 (durée de la partie : 1:30)"


def _end(beyond):
    cut = {"part": 2, "to_s": 210.0, "from_s": 148.0, "last_part": True, "txt": CUT_TXT}
    if beyond:
        cut["later_beyond_links"] = True
    return {"period": 2, "clock": 62.0, "second": 147.8, "later_periods": [3, 4], "capture_short": cut}


def test_flag_only_when_clock_covers_remaining_link():
    end = {"period": 2, "clock": 62.0, "second": 147.8, "later_periods": [3, 4]}
    assert _later_beyond_links(end, {"to_s": 210.0})  # 62,2 s de lien restant, 1:02 au chrono
    assert not _later_beyond_links(end, {"to_s": 260.0})  # 112 s de lien restant : la fin de P2 et P3 peuvent y être
    assert not _later_beyond_links({**end, "clock": None}, {"to_s": 210.0})
    assert not _later_beyond_links({**end, "later_periods": []}, {"to_s": 210.0})


def _render(end):
    rows = [{"equipe": "A", "joueur": "4", "buts": 2}, {"equipe": "B", "joueur": "9", "buts": 1}]
    return box_score.render_html(rows, {"A": "Granville", "B": "Lille"}, discrepancies=["Buts : écart"],
                                 missing_periods=[3, 4], video_end=end)


def test_statistics_page_says_later_periods_unfilmed():
    html = _render(_end(True))
    assert "Périodes 3, 4 sans événement codé, non filmées (dans aucun lien du match" in html
    assert "fin de P2 pas encore mesurée" in html
    assert "à coder une fois capturées" not in html
    old = _render(_end(False))  # suite du lien assez longue : inchangé
    assert "pas encore mesurées" in old and "à coder une fois capturées" in old


def test_score_check_note_says_unfilmed():
    note = _missing_after_video_end_note([3, 4], _end(True))
    assert note.startswith(", non filmées (dans aucun lien du match")
    assert "pas encore mesurées" in _missing_after_video_end_note([3, 4], _end(False))
