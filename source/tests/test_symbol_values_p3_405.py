"""P3-405 : type ou issue écrits en symbole / émoji (« ⚽ », « ✓ ») : avant « type inconnu '' » (valeur effacée du message)
et « issue du tir manquante » alors qu'elle est écrite. Jamais traduits (un ✓ peut vouloir dire but ou tir cadré) ; les
cases « vides » écrites avec un tiret gardent leur sens."""
from analytics.app_bridge import merge_csv_files

H = "periode,chrono,equipe,bonnet,type,issue,situation\n"


def _one(cells):
    csv, _rows, errs, _dup = merge_csv_files([("x.csv", (H + "1,7:00,A,5," + cells + "\n").encode())])[:4]
    body = csv.splitlines()[1:]
    return (body[0].split(",")[:7] if body else None), errs


def test_symbol_type_is_quoted_in_refusal():
    for t in ("⚽", "✓", "🤽"):
        row, errs = _one(t + ",but,")
        assert row is None and "type illisible « " + t + " »" in errs[0], errs


def test_symbol_shot_issue_is_quoted_not_called_missing():
    for issue in ("✓", "✗", "❌"):
        row, errs = _one("tir," + issue + ",")
        assert row is None and "issue du tir illisible « " + issue + " »" in errs[0] and "manquante" not in errs[0]


def test_dash_placeholders_keep_their_meaning():
    row, errs = _one("tir,-,")
    assert row is None and "manquante" in errs[0]
    row, errs = _one("exclusion,-,-")
    assert row is not None and row[4] == "exclusion", errs
