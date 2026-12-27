"""P1-1543 (sonde du passage 579, variante de P1-1541) : parties vidéo qui se RECOUVRENT, le but du passage commun est
codé dans les deux timelines avec un chrono qui diffère d'1 s (P1 1:45 dans Partie1, 1:44 dans Partie2). Avant : gardé
deux fois (2–1 au lieu de 1–1), seulement « doublon probable » dans les contrôles de cohérence. Désormais : compté une
fois (au chrono du premier fichier), et c'est dit. Loin des bords des parties, autre joueuse, écart > 2 s, même partie
ou vidéo d'un seul tenant : inchangé."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import REFILMED_MARK, merge_csv_files

H = "periode,chrono,equipe,joueur,type,issue,video_s,partie\n"
ALIASES = {"granville": "A", "lille": "B"}
P1 = H + "1,1:45,Granville,4,tir,but,75,1\n"


def _p2(clock="1:44", player="4", video="5"):
    return H + f"1,{clock},Granville,{player},tir,but,{video},2\n1,1:00,Lille,9,tir,but,50,2\n"


def _merge(files, offsets=(0, 90)):
    conflicts = []
    _, parsed, errors, dups = merge_csv_files([(n, t.encode()) for n, t in files], conflicts=conflicts,
                                              aliases=ALIASES, part_offsets=list(offsets) if offsets else None)
    assert not errors, errors
    return parsed, dups, conflicts


def _goals(parsed):
    return [e for e in parsed if e["type"] == "tir" and e["issue"] == "but"]


def test_refilmed_goal_with_clock_one_second_off_counted_once():
    parsed, dups, conflicts = _merge([("Partie1.csv", P1), ("Partie2.csv", _p2())])
    goals = _goals(parsed)
    assert len(goals) == 2 and dups == 1  # avant : 3 buts (2–1)
    assert sorted(e["chrono"] for e in goals if e["equipe"] == "A") == [105]  # chrono du premier fichier gardé
    note = next(c for c in conflicts if REFILMED_MARK in c)
    assert note.startswith("Partie2.csv : même action que Partie1.csv (P1 01:45, but A #4)")
    assert "(01:45 dans Partie1.csv, 01:44 ici)" in note and "compté une seule fois" in note
    assert "fichier 1 à 1:15, fichier 2 à 0:05" in note


def test_reverse_import_order_also_counted_once():
    parsed, dups, conflicts = _merge([("Partie2.csv", _p2()), ("Partie1.csv", P1)])
    assert len(_goals(parsed)) == 2 and dups == 1


def test_unchanged_when_evidence_is_weaker():
    cases = [
        _p2(clock="1:40"),            # 5 s d'écart : peut-être deux buts (ou autre erreur) : rien n'est affirmé
        _p2(player="7"),              # autre joueuse ET autre chrono
        _p2(video="130"),             # loin du début de la partie 2 (pas un passage commun)
    ]
    for text in cases:
        parsed, dups, conflicts = _merge([("Partie1.csv", P1), ("Partie2.csv", text)])
        assert len(_goals(parsed)) == 3 and not any(REFILMED_MARK in c for c in conflicts), text
    far = H + "1,1:45,Granville,4,tir,but,20,1\n"  # partie 1 de 5:00 : à 4:40 de sa fin, pas un passage commun
    parsed, _, conflicts = _merge([("Partie1.csv", far), ("Partie2.csv", _p2())], offsets=(0, 300))
    assert len(_goals(parsed)) == 3 and not any(REFILMED_MARK in c for c in conflicts)
    same_part = H + "1,1:44,Granville,4,tir,but,85,1\n"
    parsed, _, conflicts = _merge([("Partie1.csv", P1), ("autre.csv", same_part)])
    assert len(_goals(parsed)) == 2 and not any(REFILMED_MARK in c for c in conflicts)
    one = H.replace(",partie", "")
    parsed, _, conflicts = _merge([("a.csv", one + "1,1:45,Granville,4,tir,but,75\n"),
                                   ("b.csv", one + "1,1:44,Granville,4,tir,but,95\n")], offsets=None)
    assert len(_goals(parsed)) == 2 and not any(REFILMED_MARK in c for c in conflicts)
