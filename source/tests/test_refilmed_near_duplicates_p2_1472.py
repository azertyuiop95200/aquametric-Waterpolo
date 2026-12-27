"""P2-1472 : un journal par fichier vidéo (P2-1394) quand les fichiers vidéo se recouvrent (Q1b.mp4 reprend ~40 s avant la
fin de Q1a.mp4, P2-1470) : le but codé à la fin de Q1a.csv (P1 0:42, 558 s) et au début de Q1b.csv (P1 0:40, 0 s du
fichier 2 = 600 s) était signalé « sans doute la même action relevée par deux personnes » — cause fausse (sonde du
passage 548). La cause dite est désormais le passage filmé deux fois ; deux codeurs d'une même vidéo gardent l'ancienne.
P1-1543 (passage 579) : ce but (même joueuse, 2 s de jeu d'écart, fin d'une partie / début de la suivante) n'est plus
seulement signalé « 1 but de trop, rien n'est retiré » : il est compté une seule fois, et c'est dit (même cause)."""
from analytics.app_bridge import merge_csv_files

H = "periode,chrono,equipe,joueur,type,issue,video_s\n"
SPANS = [("Q1a.mp4", 0, 600), ("Q1b.mp4", 600, 640)]


def test_meme_but_dans_le_recouvrement_de_deux_fichiers_video():
    a = H + "1,1:20,A,7,tir,arret,520\n1,0:42,A,7,tir,but,558\n"
    b = H + "1,0:40,A,7,tir,but,0\n1,0:10,B,3,tir,but,30\n2,7:30,A,4,tir,arret,150\n"
    conflicts = []
    _, parsed, _, dups = merge_csv_files([("Q1a.csv", a), ("Q1b.csv", b)], conflicts=conflicts, part_spans=SPANS,
                                         part_offsets=[0, 600])
    goals = [e for e in parsed if e["type"] == "tir" and e["issue"] == "but"]
    assert len(goals) == 2 and dups == 1, conflicts  # P1-1543 : le but refilmé n'est plus compté deux fois
    near = [c for c in conflicts if "même action que" in c]
    assert len(near) == 1, conflicts
    assert "passage filmé deux fois" in near[0] and "fichier 1 à 9:18, fichier 2 à 0:00" in near[0]
    assert "compté une seule fois" in near[0] and "(00:42 dans Q1a.csv, 00:40 ici)" in near[0]
    assert "deux personnes" not in near[0]
    assert not any("dans deux fichiers à 5 s" in c for c in conflicts)  # plus de « 1 but de trop » : il est retiré


def test_deux_codeurs_de_la_meme_video_cause_inchangee():
    a = H + "1,0:42,A,7,tir,but,558\n"
    b = H + "1,0:40,A,7,tir,but,560\n"
    conflicts = []
    merge_csv_files([("codeur1.csv", a), ("codeur2.csv", b)], conflicts=conflicts)
    near = [c for c in conflicts if "dans deux fichiers à 5 s" in c]
    assert len(near) == 1 and "deux personnes" in near[0] and "filmé deux fois" not in near[0]
    # Sans instant vidéo : même cause qu'avant.
    conflicts = []
    merge_csv_files([("c1.csv", "periode,chrono,equipe,joueur,type,issue\n1,0:42,A,7,tir,but\n"),
                     ("c2.csv", "periode,chrono,equipe,joueur,type,issue\n1,0:40,A,7,tir,but\n")], conflicts=conflicts)
    assert any("deux personnes" in c for c in conflicts)
