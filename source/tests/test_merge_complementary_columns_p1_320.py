"""P1-320 (généralise P1-319) : la même action dans deux sources dont les colonnes se complètent (ex. feuille de match
avec la passeuse, export vidéo avec la position x/y et l'instant) était gardée DEUX fois — but compté deux fois.
Elle est maintenant gardée une fois, complétée. Valeurs contradictoires ou plusieurs candidates = rien fusionné."""
from analytics.app_bridge import merge_csv_files
from analytics.events import load_events

SHEET = "periode,chrono,equipe,joueur,type,issue,passeur\n1,7:30,A,4,tir,but,7\n1,5:00,B,9,tir,arret,\n"
VIDEO = "periode,chrono,equipe,joueur,type,issue,x,y,video_s\n1,7:30,A,4,tir,but,3,5,40\n1,5:00,B,9,tir,arret,6,2,190\n"


def _merge(*files):
    conflicts = []
    text, _, errors, dup = merge_csv_files(list(files), conflicts=conflicts)
    events, _ = load_events(text)
    return events, errors, dup, conflicts


def test_complementary_columns_merge_into_one_action():
    events, errors, dup, conflicts = _merge(("feuille.csv", SHEET), ("video.csv", VIDEO))
    assert not errors and not conflicts and dup == 2
    assert len(events) == 2
    goal = next(e for e in events if e["issue"] == "but")
    assert (goal["joueur2"], goal["x"], goal["y"], goal["video_s"]) == ("7", 3.0, 5.0, 40.0)
    assert sum(1 for e in events if e["issue"] == "but") == 1  # score 1 – 0, pas 2 – 0


def test_order_of_sources_does_not_matter():
    a, *_ = _merge(("video.csv", VIDEO), ("feuille.csv", SHEET))
    b, *_ = _merge(("feuille.csv", SHEET), ("video.csv", VIDEO))
    key = lambda evs: sorted((e["chrono"], e["joueur2"], e["x"], e["video_s"]) for e in evs)
    assert key(a) == key(b)


def test_contradicting_values_are_not_merged():
    other = "periode,chrono,equipe,joueur,type,issue,x,y\n1,7:30,A,4,tir,but,9,5\n"
    events, _, dup, conflicts = _merge(("video.csv", VIDEO), ("autre.csv", other))
    assert dup == 0 and sum(1 for e in events if e["issue"] == "but") == 2
    assert any("détails différents" in c for c in conflicts)
    other = "periode,chrono,equipe,joueur,type,issue,passeur\n1,7:30,A,4,tir,but,8\n"
    events, _, dup, _ = _merge(("feuille.csv", SHEET), ("autre.csv", other))
    assert dup == 0 and sum(1 for e in events if e["issue"] == "but") == 2


def test_same_file_and_ambiguous_candidates_untouched():
    # Deux lignes d'un MÊME fichier : jamais fusionnées entre elles.
    same = "periode,chrono,equipe,joueur,type,issue,x,y\n1,7:30,A,4,tir,but,3,5\n1,7:30,A,4,tir,but,,\n"
    events, _, dup, _ = _merge(("un.csv", same))
    assert dup == 0 and len(events) == 2
    # Deux candidates possibles dans l'autre fichier : rien n'est fusionné (on ne choisit pas au hasard).
    two = "periode,chrono,equipe,joueur,type,issue,x,y\n1,7:30,A,4,tir,but,3,5\n1,7:30,A,4,tir,but,6,1\n"
    for files in ((("deux.csv", two), ("feuille.csv", SHEET)), (("feuille.csv", SHEET), ("deux.csv", two))):
        events, _, dup, _ = _merge(*files)  # quel que soit l'ordre des fichiers
        assert dup == 0 and sum(1 for e in events if e["issue"] == "but") == 3


def test_team_level_shot_merges_with_named_shooter_p1_321():
    team = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,,tir,but\n1,6:00,A,,perte,\n"
    named = "periode,chrono,equipe,joueur,type,issue,x,y\n1,7:30,A,4,tir,but,3,5\n1,6:00,A,5,perte,,\n"
    for files in ((("equipe.csv", team), ("video.csv", named)), (("video.csv", named), ("equipe.csv", team))):
        events, _, dup, conflicts = _merge(*files)
        goals = [e for e in events if e["issue"] == "but"]
        assert len(goals) == 1 and goals[0]["joueur"] == "4" and goals[0]["x"] == 3.0
        # Autre action (perte) : la joueuse reste dans l'identité — deux lignes gardées, signalées.
        assert sum(1 for e in events if e["type"] == "perte") == 2 and dup == 1
        assert any("perte A" in c for c in conflicts)
    # Deux tireuses différentes nommées : jamais fusionnées.
    other = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,9,tir,but\n"
    events, _, dup, _ = _merge(("video.csv", named), ("autre.csv", other))
    assert sum(1 for e in events if e["issue"] == "but") == 2 and dup == 0
