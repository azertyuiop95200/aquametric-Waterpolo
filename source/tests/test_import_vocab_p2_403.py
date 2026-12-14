"""P2-403 : dépassement des 30 s codé comme TYPE (« 30 secondes », « Shot clock ») = perte ; tir de PENALTY « sauvé » /
« stoppé » / « repoussé » = arrêt (seule la gardienne défend un penalty) ; « stoppé » sur un tir ordinaire refusé avec la
raison (arrêté ou contré ?) ; double exclusion et jet neutre refusés avec la raison (avant : « type inconnu »)."""
from analytics.app_bridge import merge_csv_files

H = "periode,chrono,equipe,bonnet,type,issue,situation\n"


def _one(cells):
    csv, _rows, errs, _dup = merge_csv_files([("x.csv", (H + "1,7:00,A,5," + cells + "\n").encode())])[:4]
    body = csv.splitlines()[1:]
    return (body[0].split(",")[:7] if body else None), errs


def test_shot_clock_violation_as_type_is_turnover():
    for t in ("30 secondes", "30 s", "30s", "Shot clock", "Dépassement des 30 secondes", "Violation 30 s"):
        row, errs = _one(t + ",,")
        assert row is not None and row[4] == "perte" and row[2] == "A", (t, errs)


def test_shot_clock_reset_still_not_counted():
    row, errs = _one("Shot clock reset,,")
    assert row is None and "arrêt de jeu" in errs[0]


def test_penalty_saved_or_stopped_is_keeper_save():
    for issue in ("Sauvé", "Stoppé", "Repoussé"):
        assert _one("Penalty," + issue + ",")[0] == ["1", "7:00", "A", "5", "tir", "arret", "penalty"], issue
        assert _one("Tir," + issue + ",penalty")[0] == ["1", "7:00", "A", "5", "tir", "arret", "penalty"], issue


def test_open_play_stopped_shot_stays_ambiguous():
    for issue in ("Stoppé", "Sauvé", "Repoussé"):
        row, errs = _one("Tir," + issue + ",")
        assert row is None and "ambiguë" in errs[0] and "contré" in errs[0], issue


def test_double_exclusion_refused_with_reason():
    for t in ("Double exclusion", "Exclusion double", "Double ejection"):
        row, errs = _one(t + ",,")
        assert row is None and "double exclusion" in errs[0] and "inconnu" not in errs[0], t


def test_neutral_throw_refused_with_reason():
    for t in ("Neutre", "Ballon neutre", "Jet neutre"):
        row, errs = _one(t + ",,")
        assert row is None and "remise en jeu" in errs[0], t
