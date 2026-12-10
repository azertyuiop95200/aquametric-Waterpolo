"""P1-322 : une source qui ne code aucune situation (feuille de match) et une autre qui code « supériorité » pour le même
tir : avant, deux tirs (but compté deux fois) car la situation vide est lue « jeu placé ». Maintenant une seule action,
avec la situation codée. Une source qui code des situations ailleurs : vide = jeu placé = contradiction, rien fusionné."""
from analytics.app_bridge import merge_csv_files
from analytics.events import load_events

SHEET = "periode,chrono,equipe,joueur,type,issue,passeur\n1,7:30,A,4,tir,but,7\n1,5:00,B,9,tir,arret,\n"
VIDEO = ("periode,chrono,equipe,joueur,type,issue,situation,x,y\n"
         "1,7:30,A,4,tir,but,superiorite,3,5\n1,5:00,B,9,tir,arret,,6,2\n")


def _merge(*files):
    conflicts = []
    text, _, errors, dup = merge_csv_files(list(files), conflicts=conflicts)
    events, _ = load_events(text)
    return events, errors, dup, conflicts


def test_uncoded_situation_completes_with_coded_one_any_order():
    for files in ((("feuille.csv", SHEET), ("video.csv", VIDEO)), (("video.csv", VIDEO), ("feuille.csv", SHEET))):
        events, errors, dup, conflicts = _merge(*files)
        assert not errors and dup == 2 and len(events) == 2
        goals = [e for e in events if e["issue"] == "but"]
        assert len(goals) == 1  # 1 – 0, pas 2 – 0
        assert (goals[0]["situation"], goals[0]["joueur2"], goals[0]["x"]) == ("superiorite", "7", 3.0)
        assert not any("détails différents" in c for c in conflicts)


def test_blank_means_even_strength_when_source_codes_situations():
    other = ("periode,chrono,equipe,joueur,type,issue,situation,passeur\n"
             "1,7:30,A,4,tir,but,,7\n1,3:00,A,5,tir,arret,contre_attaque,\n")
    for files in ((("autre.csv", other), ("video.csv", VIDEO)), (("video.csv", VIDEO), ("autre.csv", other))):
        events, _, _, conflicts = _merge(*files)
        assert sum(1 for e in events if e["issue"] == "but") == 2  # contradiction : gardés et signalés
        assert any("détails différents" in c for c in conflicts)


def test_two_coded_different_situations_not_merged():
    other = "periode,chrono,equipe,joueur,type,issue,situation\n1,7:30,A,4,tir,but,contre_attaque\n"
    events, _, dup, _ = _merge(("video.csv", VIDEO), ("autre.csv", other))
    assert dup == 0 and sum(1 for e in events if e["issue"] == "but") == 2


def test_non_shot_actions_unchanged():
    a = "periode,chrono,equipe,joueur,type,issue\n1,6:00,A,5,perte,\n"
    b = "periode,chrono,equipe,joueur,type,issue,situation\n1,6:00,A,5,perte,,superiorite\n"
    events, _, dup, _ = _merge(("a.csv", a), ("b.csv", b))
    assert len(events) == 2 and dup == 0
