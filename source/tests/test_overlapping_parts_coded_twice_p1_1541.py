"""P1-1541 : deux parties vidéo qui se RECOUVRENT (enregistrement relancé 20 s avant la fin du précédent), chaque timeline
code ce qu'elle voit : le but filmé dans le passage commun est codé dans les DEUX fichiers (mêmes période, chrono, équipe,
joueuse, issue ; instants vidéo dans deux parties différentes). Avant (sonde du passage 578) : gardé deux fois, score 2–1
au lieu de 1–1, seulement « recouvrement à vérifier, détails différents ». Désormais : compté une fois, et c'est dit.
Même partie, une valeur différente ou vidéo d'un seul tenant : inchangé (P1-319 / P1-320)."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import REFILMED_MARK, merge_csv_files

H = "periode,chrono,equipe,joueur,type,issue,video_s,partie\n"
ALIASES = {"granville": "A", "lille": "B"}
P1 = H + "1,1:45,Granville,4,tir,but,75,1\n"
P2 = H + "1,1:45,Granville,4,tir,but,5,2\n1,1:00,Lille,9,tir,but,50,2\n"


def _merge(files, offsets=(0, 90)):
    conflicts = []
    _, parsed, errors, dups = merge_csv_files([(n, t.encode()) for n, t in files], conflicts=conflicts,
                                              aliases=ALIASES, part_offsets=list(offsets) if offsets else None)
    assert not errors, errors
    return parsed, dups, conflicts


def test_goal_coded_in_both_overlapping_parts_counted_once():
    parsed, dups, conflicts = _merge([("Partie1.csv", P1), ("Partie2.csv", P2)])
    goals = [e for e in parsed if e["type"] == "tir" and e["issue"] == "but"]
    assert len(goals) == 2 and dups == 1  # avant : 3 buts (2–1 au lieu de 1–1)
    note = next(c for c in conflicts if REFILMED_MARK in c)
    assert note.startswith("Partie2.csv : même action que Partie1.csv (P1 01:45, but A #4)")
    assert "fichier 1 à 1:15, fichier 2 à 0:05" in note and "comptée une seule fois" in note
    assert not any("même instant que" in c for c in conflicts)


def test_same_part_or_different_value_unchanged():
    same_part = H + "1,1:45,Granville,4,tir,but,60,1\n"  # deux instants de la même partie : rien n'est affirmé
    parsed, dups, conflicts = _merge([("Partie1.csv", P1), ("autre.csv", same_part)])
    assert len(parsed) == 2 and dups == 0
    other_player = H + "1,1:45,Granville,7,tir,but,5,2\n"
    parsed, dups, conflicts = _merge([("Partie1.csv", P1), ("Partie2.csv", other_player)])
    assert len(parsed) == 2 and not any(REFILMED_MARK in c for c in conflicts)


def test_single_video_unchanged():
    one = H.replace(",partie", "") + "1,1:45,Granville,4,tir,but,5\n"
    parsed, dups, conflicts = _merge([("a.csv", H.replace(",partie", "") + "1,1:45,Granville,4,tir,but,75\n"),
                                      ("b.csv", one)], offsets=None)
    assert len(parsed) == 2 and not any(REFILMED_MARK in c for c in conflicts)


def test_team_name_in_note():
    from match_stats_routes import _overlap_team_names
    out = _overlap_team_names(["Partie2.csv : même action que Partie1.csv (P1 01:45, but A #4), codée…"],
                              ("Granville", "Lille"))
    assert "(P1 01:45, but Granville #4)" in out[0]
