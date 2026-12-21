"""P2-733 : issues de tir accordées au féminin (« Ratée », « Manquée », « Bloquée », « Parée », « Marquée », « Sauvée »,
« Non cadrée »…) et « loupé » / « pas de but » : avant « issue de tir inconnue » (sans la raison du refus, et le tir
non marqué rejeté n'était pas compté dans l'avertissement de réussite surestimée, P1-716). Une issue sans ambiguïté
est lue ; une issue ambiguë reste refusée AVEC sa raison ; rien n'est deviné."""
import pytest

from analytics import app_bridge


def _merge(issue, type_="tir"):
    text = f"periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,5,{type_},{issue}\n"
    out, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    return out.splitlines()[1:], errors


@pytest.mark.parametrize("issue,expected", [
    ("Bloquée", "contre"), ("Parée", "arret"), ("Marquée", "but"), ("Non cadrée", "hors_cadre"),
    ("Ratée (arrêt)", "arret"), ("Manquée - poteau", "poteau"), ("Arrêtée", "arret"), ("Contrée", "contre"),
])
def test_unambiguous_feminine_issue_is_read(issue, expected):
    rows, errors = _merge(issue)
    assert errors == []
    assert rows and rows[0].split(",")[5] == expected


@pytest.mark.parametrize("issue,word", [
    ("Ratée", "rate"), ("Manquée", "manque"), ("Loupé", "loupe"), ("Loupée", "loupe"), ("Foiré", "foire"),
    ("Sauvée", "sauve"), ("Repoussée", "repousse"), ("Cadrée", "cadre"), ("Déviée", "devie"),
    ("Non marquée", "non_marque"), ("Pas de but", "non_marque"), ("Non réussi", "non_marque"),
])
def test_ambiguous_feminine_issue_refused_with_its_reason(issue, word):
    rows, errors = _merge(issue)
    assert rows == []
    assert len(errors) == 1 and f"« {word} » ambiguë" in errors[0] and "inconnue" not in errors[0]


def test_unknown_feminine_word_stays_unknown():
    rows, errors = _merge("Entrée")
    assert rows == [] and "inconnue" in errors[0]


def test_feminine_missed_shot_counted_as_rejected_non_goal():
    sink = {}
    token = app_bridge.REJECTED_ROWS.set(sink)
    try:
        _, rows, errors, _ = app_bridge.merge_csv_files([("m.csv", (
            "periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,5,tir,but\n1,6:00,A,6,tir,Ratée\n"
            "1,5:00,A,7,tir,Loupée\n").encode())])
    finally:
        app_bridge.REJECTED_ROWS.reset(token)
    assert len(rows) == 1 and len(errors) == 2
    assert app_bridge.rejected_shots(errors, sink) == {
        "A": {"tirs": 2, "non_marques": 2, "bonnets_non_marques": ["6", "7"]}}


def test_combined_type_cell_with_feminine_issue():
    rows, errors = _merge("arrêtée", type_="Tir - Ratée")
    assert errors == [] and rows[0].split(",")[4:6] == ["tir", "arret"]
    rows, errors = _merge("", type_="Tir - Ratée")
    assert rows == [] and "« rate » ambiguë" in errors[0]
