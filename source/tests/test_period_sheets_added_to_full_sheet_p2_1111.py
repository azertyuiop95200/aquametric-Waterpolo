"""P2-1111 : feuille(s) par joueuse d'une période (« Q2.csv », « Q1.csv » + « Q2.csv » + « Q3.csv », « MT1.csv ») AJOUTÉE(S) à une feuille du match ENTIER
déjà enregistrée : avant, réunies ligne à ligne avec elle (valeurs « ignorées » en erreurs, joueuses absentes de la feuille du match ajoutées avec les
totaux d'un seul quart) et « période(s) non lue(s), déclarer la période » ou « ajouter les autres : additionnées » (faux ici). Maintenant : rien n'est
mélangé, la feuille enregistrée reste inchangée, et c'est dit."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_period_player_sheets_added_one_by_one_p1_1090 as base

NEW_PLAYER_Q2 = 'Equipe;Bonnet;Buts;Tirs\nGranville;5;2;3\nGranville;9;1;1\nLille;4;1;1\n'


def test_some_quarters_added_to_full_sheet_leave_it_unchanged_and_say_why():
    client = base._client()
    for files in ([("Q1.csv", base.Q[1]), ("Q2.csv", base.Q[2]), ("Q3.csv", base.Q[3])], [("Q2.csv", NEW_PLAYER_Q2)], [("MT1.csv", base.MT[1])]):
        mid = base._new(client)
        before = base._box(mid)
        out = base._import(client, mid, files, "ajouter")
        assert not out["erreurs"], out["erreurs"]
        assert base._box(mid) == before  # aucune joueuse ajoutée avec les totaux d'un seul quart
        said = " ".join(out["points_a_verifier_feuille"])
        assert "lue(s) dans leur nom" in said and "Non ajoutée(s)" in said and "match ENTIER" in said
        assert "non lue" not in said and "seront additionnées" not in said


def test_quarters_one_by_one_from_a_quarter_still_summed():
    client = base._client()
    mid = base._new(client)
    base._import(client, mid, [("Q1.csv", base.Q[1])], "remplacer")
    for q in (2, 3, 4):
        base._import(client, mid, [(f"Q{q}.csv", base.Q[q])], "ajouter")
    assert base._box(mid) == [("A", "5", 4, 7), ("B", "4", 2, 4)]
