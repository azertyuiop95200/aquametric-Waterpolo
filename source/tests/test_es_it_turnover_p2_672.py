"""P2-672 : pertes / balles volées / poteaux espagnols et italiens ; « de balle » n'est pas la raison d'une perte."""
import pytest

from analytics.app_bridge import merge_csv_files


def _row(label):
    csv = f"periode;chrono;equipe;bonnet;type\n1;05:00;A;5;{label}\n"
    text, _parsed, errors, _dup = merge_csv_files([("f.csv", csv.encode())])
    lines = text.splitlines()
    assert not errors, errors
    assert len(lines) == 2, text
    head = lines[0].split(',')
    return dict(zip(head, lines[1].split(',')))


@pytest.mark.parametrize("label", ["Pérdida de balón", "Pérdida de posesión", "Perdita di palla", "Perte du ballon",
                                   "Turnover of possession", "Perdita", "Balón perdido"])
def test_turnover_ball_complement_is_not_a_reason(label):
    r = _row(label)
    assert r["type"] == "perte" and r["issue"] == ""
    assert "raison" not in r.get("note", "")


@pytest.mark.parametrize("label,reason", [("Perte de balle (mauvaise passe)", "raison : mauvaise passe"),
                                          ("Pérdida de balón - pase malo", "raison : pase malo"),
                                          ("Perte - Balle tenue", "raison : balle tenue")])
def test_real_reason_kept_after_ball_complement(label, reason):
    r = _row(label)
    assert r["type"] == "perte" and r["note"] == reason


def test_shot_clock_reason_after_ball_complement():
    assert _row("Perdita di palla - 30 secondi")["issue"] == "fin_30s"


@pytest.mark.parametrize("label", ["Palla rubata", "Balón robado"])
def test_stolen_ball_is_interception(label):
    assert _row(label)["type"] == "interception"


@pytest.mark.parametrize("label", ["Palo", "Larguero", "Traversa", "Tiro - Larguero"])
def test_post_and_bar_alone_is_shot_on_post(label):
    r = _row(label)
    assert (r["type"], r["issue"]) == ("tir", "poteau")


def test_recupero_still_refused():
    csv = "periode;chrono;equipe;bonnet;type\n1;05:00;A;5;Recupero\n"
    text, _p, errors, _d = merge_csv_files([("f.csv", csv.encode())])
    assert len(text.splitlines()) == 1 and errors
