"""P2-244 : chronologie unifiée (page résultat, rapport portable) — seule la tireuse était affichée : la gardienne
d'un arrêt codé seul apparaissait « Tir Rouen — Arrêt » sans personne, la passe décisive et la joueuse ayant provoqué
une exclusion étaient perdues. Seules les colonnes codées sont reprises, rien n'est déduit."""
from analytics.app_bridge import coding_summary
from services.unified_timeline import unified_timeline

CSV = ("periode,chrono,equipe,joueur,nom,type,issue,joueur2,gardienne,situation\n"
       "1,7:40,A,4,Léa Morel,tir,but,7,,\n"
       "1,7:00,B,9,,tir,arret,,1,\n"
       "1,6:30,A,7,,exclusion,,5,,\n"
       "2,5:30,A,4,,tir,but,7,,penalty\n")


def _rows():
    summary = coding_summary(CSV, names={"A": "Granville", "B": "Rouen"})
    return unified_timeline(coded=summary["timeline"], names={"A": "Granville", "B": "Rouen"})["rows"]


def test_assist_keeper_and_drawn_exclusion_are_shown():
    rows = _rows()
    assert "passe déc. #7" in rows[0]["detail"]
    assert "gardienne #1" in rows[1]["detail"]
    assert "provoquée par #5" in rows[2]["detail"]


def test_no_assist_on_a_penalty_and_nothing_invented():
    rows = _rows()
    assert "passe déc." not in rows[3]["detail"]
    assert "gardienne" not in rows[0]["detail"]


def test_pure_function_without_second_player_is_unchanged():
    rows = unified_timeline(coded=[dict(periode=1, chrono="07:00", equipe="A", joueur="4", type="tir", issue="but",
                                        issue_label="But", video_s=None)])["rows"]
    assert rows[0]["detail"] == "But"
