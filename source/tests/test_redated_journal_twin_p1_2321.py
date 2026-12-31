"""P1-2321 (sonde 672) : journal à temps vidéo importé sans chrono, la même timeline réimportée avec ses chronos, puis le
journal daté au tableau : chaque but comptait deux fois (même instant vidéo, chrono lu au tableau à 1 s du chrono saisi).
Désormais compté une fois (la ligne déjà gardée reste), et c'est dit. Autre instant vidéo, autre joueuse, aucune ligne datée
au tableau, écart de chrono > 2 s : inchangé."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import REFILMED_MARK, merge_csv_files

ALIASES = {"granville": "A", "lille": "B"}
CODED = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
         "1,1:01,Granville,4,tir,but,30\n2,7:30,Lille,9,tir,but,145\n")


def _readings():
    # Q1 de 0 à 90 s (1:30 → 0:00), Q2 de 115 s (8:00 → …) : à 30 s le tableau lit P1 1:00.
    q1 = [(float(t), 1, 90 - t) for t in range(0, 91, 3)]
    q2 = [(float(t), 2, 480 - (t - 115)) for t in range(115, 206, 3)]
    return [{"second": s, "period": p, "clock_seconds": c, "home_score": 0, "away_score": 0, "ocr_confidence": .9}
            for s, p, c in q1 + q2]


def _merge(files, scoreboard=None):
    conflicts = []
    _, parsed, errors, dups = merge_csv_files([(n, t.encode()) for n, t in files], conflicts=conflicts, aliases=ALIASES,
                                              scoreboard=scoreboard)
    assert not errors, errors
    return parsed, dups, conflicts


def _goals(parsed):
    return [e for e in parsed if e["type"] == "tir" and e["issue"] == "but"]


def test_journal_dated_at_board_does_not_double_a_coded_goal():
    journal = "equipe,joueur,type,issue,video_s\nGranville,4,tir,but,30\nLille,9,tir,but,145\n"
    parsed, dups, conflicts = _merge([("codage existant", CODED), ("Match.xml", journal)], scoreboard=_readings())
    goals = _goals(parsed)
    assert len(goals) == 2 and dups == 2, goals  # avant : 3 buts (Granville compté deux fois)
    assert [e["chrono"] for e in goals if e["equipe"] == "A"] == [61]  # la ligne déjà gardée reste
    note = next(c for c in conflicts if REFILMED_MARK in c)
    assert note.startswith("Match.xml : même action que codage existant (P1 01:01, but A #4), au même instant vidéo (0:30)")
    assert "(01:01 dans codage existant, 01:00 ici ; 01:00 lu au tableau, à ± 1,5 s)" in note and "compté une seule fois" in note


def test_file_with_clocks_after_a_dated_journal():
    dated = ("periode,chrono,equipe,joueur,type,issue,video_s,note\n"
             "1,1:00,Granville,4,tir,but,30,période/chrono lus au tableau (vidéo)\n")
    parsed, dups, conflicts = _merge([("codage existant", dated), ("Match.xml", "periode,chrono,equipe,joueur,type,issue,video_s\n"
                                                                              "1,1:01,Granville,4,tir,but,30\n")])
    assert len(_goals(parsed)) == 1 and dups == 1
    assert any("(01:00 dans codage existant, 01:01 ici ; 01:00 lu au tableau" in c for c in conflicts), conflicts


def test_unchanged_without_proof():
    head = "periode,chrono,equipe,joueur,type,issue,video_s,note\n"
    mark = "période/chrono lus au tableau (vidéo)"
    cases = [
        "1,1:00,Granville,4,tir,but,30,\n",            # aucune ligne datée au tableau
        f"1,1:00,Granville,4,tir,but,34,{mark}\n",     # instant vidéo différent (4 s)
        f"1,1:00,Granville,7,tir,but,30,{mark}\n",     # autre joueuse
        f"1,0:57,Granville,4,tir,but,30,{mark}\n",     # chrono à 4 s
        f"1,1:00,Granville,4,tir,arret,30,{mark}\n",   # tir arrêté : une joueuse peut retirer en 2 s
    ]
    for row in cases:
        coded = head + "1,1:01,Granville,4,tir," + ("arret" if "arret" in row else "but") + ",30,\n"
        parsed, dups, conflicts = _merge([("codage existant", coded), ("Match.xml", head + row)])
        assert len(parsed) == 2 and dups == 0, (row, parsed)
        assert not any(REFILMED_MARK in c for c in conflicts), (row, conflicts)
