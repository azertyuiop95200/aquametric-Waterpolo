"""P2-492 : colonne période absente et nom de fichier / de feuille qui CONTIENT une période non lue faute d'être sans
ambiguïté (« Q1 Granville.csv », « match_q2.csv », « P3_stats.csv ») : avant, seulement « colonnes obligatoires
absentes : periode ». Le refus dit maintenant pourquoi le nom n'est pas lu et comment le renommer ; la période n'est
JAMAIS déduite de ces noms (décision P2-51 inchangée)."""
from analytics.app_bridge import merge_csv_files, period_from_name

from tests.test_analytics_xlsx_sheets import _workbook

ACTIONS = "chrono,equipe,joueur,type,issue\n7:00,A,4,tir,but\n"


def _errors(name, text=ACTIONS):
    _, parsed, errors, _ = merge_csv_files([(name, text)])
    assert not parsed
    return errors


def test_period_token_in_name_is_explained_not_read():
    for name, token in (("Q1 Granville.csv", "Q1"), ("match_q2.csv", "q2"), ("P3_stats.csv", "P3")):
        assert period_from_name(name) is None  # toujours non lu (P2-51)
        err = _errors(name)
        assert len(err) == 1 and "colonnes obligatoires absentes : periode (" in err[0]
        assert f"le nom contient « {token} »" in err[0] and f"« {token}.csv »" in err[0], err


def test_several_periods_in_name():
    err = _errors("Q1-Q2.csv")
    assert "plusieurs périodes (« Q1 », « Q2 »)" in err[0] and "colonne periode" in err[0]


def test_no_period_in_name_gets_generic_hint():
    err = _errors("stats.csv")
    assert err == ["stats.csv : colonnes obligatoires absentes : periode (ajouter une colonne periode, ou importer un "
                   "fichier par période nommé Q1.csv, Q2.csv…)"]


def test_sheet_of_workbook_says_sheet():
    head = ["chrono", "equipe", "joueur", "type", "issue"]
    raw = _workbook([("Q1 Nice", [head, ["7:00", "A", 4, "tir", "but"]]), ("Q2 Nice", [head, ["6:00", "B", 3, "tir", "but"]])])
    err = _errors("m.xlsx", raw)
    assert len(err) == 2 and all("feuille ignorée" in e and "renommer la feuille « Q" in e for e in err), err
    # Feuille annexe quelconque : message inchangé (pas de conseil de période).
    raw = _workbook([("Q1", [head, ["7:00", "A", 4, "tir", "but"]]), ("Infos", [["Match", "Granville - Nice"]])])
    _, _, errors, _ = merge_csv_files([("m.xlsx", raw)])
    assert len(errors) == 1 and "le nom contient" not in errors[0] and "ajouter une colonne" not in errors[0]


def test_other_refusals_unchanged():
    assert _errors("x.csv", "foo,bar\n1,2\n") == ["x.csv : colonnes obligatoires absentes : periode, chrono, equipe, type"]
    assert "le nom contient" not in _errors("Q1 x.csv", "foo,bar\n1,2\n")[0]
