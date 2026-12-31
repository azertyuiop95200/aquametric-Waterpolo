"""P2-2270 (sonde 667 `sonde_deux_fichiers.py --duree 7:00 --sans-chrono --doublon xml2 --reimport Q2bis.xml`) :
journal à temps vidéo codé sur le fichier de la partie 2, réimporté seul dans un match en deux fichiers. Toutes ses
lignes sont refusées (« période 2 du fichier ≠ période 1 lue au tableau ») : le refus « aucun événement valide » ne
disait pas la cause, que l'avertissement P2-2162 donne (instants comptés depuis le début de la partie 2)."""
from analytics.app_bridge import merge_csv_files
from match_stats_routes import _no_valid_event_detail


def _obs(second, period, clock):
    return dict(second=second, period=period, clock_seconds=clock, ocr_confidence=0.9)


# partie 1 : P1 1:30 → 0:00 de 0 à 90 s ; partie 2 : P2 7:00 → … dès 90 s
OBS = [_obs(s, 1, 90 - s) for s in range(0, 91, 2)] + [_obs(90 + s, 2, 420 - s) for s in range(0, 120, 2)]
TEXT = "periode,video_s,equipe,joueur,type,issue\n2,40,B,9,tir,but\n2,70,A,7,tir,but\n"


def test_all_rejected_journal_says_it_was_coded_on_part_two():
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("Q2bis.csv", TEXT)], scoreboard=OBS, part_offsets=[0, 90],
                                           conflicts=conflicts)
    assert not parsed and len(errors) == 2
    detail = _no_valid_event_detail([], conflicts, errors)
    assert detail.startswith("Aucun événement valide dans le(s) fichier(s). ")
    hint_at = detail.find("semblent comptés depuis le début de la partie 2")
    assert hint_at > 0 and hint_at < detail.find("période 2 du fichier ≠ période 1")
    assert "rien n'est décalé d'office" in detail


def test_detail_unchanged_without_hint():
    errors = ["Q.csv, ligne 2 : chrono illisible"]
    assert _no_valid_event_detail(["Q1 : quarts non lus"], ["autre avertissement"], errors) == (
        "Aucun événement valide dans le(s) fichier(s). Q1 : quarts non lus · Q.csv, ligne 2 : chrono illisible")
