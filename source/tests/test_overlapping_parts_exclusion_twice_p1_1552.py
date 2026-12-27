"""P1-1552 (sonde du passage 584, suite de P1-1543) : parties vidéo qui se recouvrent, une EXCLUSION (ou un penalty
concédé, un temps mort) du passage commun codée dans les deux timelines avec un chrono qui diffère d'1 s. Avant : comptée
deux fois (« action comptée deux fois ; à vérifier, rien n'est retiré »), d'où une supériorité numérique de trop.
Désormais comptée une fois et dit, comme un but (P1-1543). Faute, exclusion sans joueuse : inchangé."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import REFILMED_MARK, merge_csv_files

H = "periode,chrono,equipe,joueur,type,issue,video_s,partie\n"
ALIASES = {"granville": "A", "lille": "B"}


def _merge(typ, player="9", clock2="1:44", video2="5"):
    conflicts = []
    p1 = H + f"1,1:45,Lille,{player},{typ},,75,1\n"
    p2 = H + f"1,{clock2},Lille,{player},{typ},,{video2},2\n1,1:00,Granville,4,tir,but,50,2\n"
    _, parsed, errors, dups = merge_csv_files([("Partie1.csv", p1.encode()), ("Partie2.csv", p2.encode())],
                                              conflicts=conflicts, aliases=ALIASES, part_offsets=[0, 90])
    assert not errors, errors
    return [e for e in parsed if e["type"] == typ], dups, conflicts


def test_exclusion_du_passage_commun_comptee_une_fois():
    rows, dups, conflicts = _merge("exclusion")
    assert len(rows) == 1 and dups == 1 and rows[0]["chrono"] == 105
    note = next(c for c in conflicts if REFILMED_MARK in c)
    assert note.startswith("Partie2.csv : même action que Partie1.csv (P1 01:45, exclusion B #9)")
    assert "exclusion comptée une seule fois, au chrono de Partie1.csv" in note
    assert not any("rien n'est retiré" in c for c in conflicts)


def test_penalty_et_temps_mort_aussi():
    rows, dups, conflicts = _merge("penalty_concede")
    assert len(rows) == 1 and any("penalty compté une seule fois" in c for c in conflicts)
    rows, dups, conflicts = _merge("temps_mort", player="")
    assert len(rows) == 1 and any("(P1 01:45, temps mort B)" in c for c in conflicts)


def test_inchange_quand_la_preuve_est_plus_faible():
    for kwargs in ({"typ": "faute"}, {"typ": "exclusion", "player": ""}, {"typ": "exclusion", "clock2": "1:40"},
                   {"typ": "exclusion", "video2": "130"}):
        rows, dups, conflicts = _merge(**kwargs)
        assert len(rows) == 2 and not any(REFILMED_MARK in c for c in conflicts), kwargs
