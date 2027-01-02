"""P3-2752 (sonde 715 : `sonde_youtube_capture.py --parties 2 --lille-saut --recapture courte-apres --feuilles q12 --tableaux
mt-juste --xml --xlsx fichiers --duree 8`) : la partie 1 du lien n'est capturée que sur 0:28 ; le bandeau passe de 0-0 à 1-1
entre 27,9 s et 90,0 s (une fenêtre « variation du score » par côté), et le but de Granville est codé à 0:30 de vidéo, dans
cette fenêtre. La chronologie unifiée les listait sans un mot (P2-2701 n'appariait que les buts candidats). Une fenêtre d'un
seul but de ce côté est maintenant appariée de même, une à une ; rien n'est fusionné ni compté."""
from services.unified_timeline import unified_timeline

NAMES = {"A": "Granville", "B": "Lille"}


def _goal(video_s, team="A", chrono="01:00"):
    return {"periode": 1, "chrono": chrono, "equipe": team, "joueur": 4, "type": "tir", "issue": "but", "video_s": video_s}


def _window(side, delta=1, lo=27.9, hi=90.0, team="Granville"):
    return {"second": hi, "event_type": f"score_change_window_{side}", "confidence_label": "MODERATE",
            "summary": "Variation de bandeau 0-0 → 1-1", "side_team": team,
            "evidence": {"bracket_start_second": lo, "bracket_end_second": hi, "delta": delta}}


def test_window_of_one_goal_paired():
    t = unified_timeline(coded=[_goal(30.0), _goal(130.0, team="B", chrono="00:50")],
                         candidates=[_window("home"), _window("away", team="Lille")], names=NAMES)
    home = next(r for r in t["rows"] if r["source"] != "codé" and r["team"] == "Granville")
    away = next(r for r in t["rows"] if r["source"] != "codé" and r["team"] == "Lille")
    coded = next(r for r in t["rows"] if r["source"] == "codé" and r["team"] == "Granville")
    assert "même but probable que le but codé de Granville (P1 01:00, 0:30 de vidéo)" in home["detail"], home["detail"]
    assert "changement de score lu au bandeau entre 0:27 et 1:30 de vidéo : même but probable" in coded["detail"]
    assert "même but probable" not in (away["detail"] or "")  # but de Lille codé à 130 s, hors fenêtre + 20 s
    assert t["counts"]["codé"] == 2 and t["counts"]["candidat à vérifier"] == 2


def test_window_of_two_goals_not_paired():
    t = unified_timeline(coded=[_goal(30.0)], candidates=[_window("home", delta=2)], names=NAMES)
    assert not any("même but probable" in (r["detail"] or "") for r in t["rows"])
