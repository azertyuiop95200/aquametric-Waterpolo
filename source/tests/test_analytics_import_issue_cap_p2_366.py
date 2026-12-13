"""P2-366 : bonnet de la gardienne (« Saved by 1 », « Saved (GK 1) ») ou de la passeuse (« Goal (assist 5) ») écrit dans la
case issue : lu seulement sans contradiction. « Saved by 7 » sans mot « gardienne » (bonnet de joueuse de champ : gardienne
ou défenseuse qui contre ?), gardienne différente déjà en colonne, passeuse = tireuse : refus listé, jamais deviné."""
from analytics.app_bridge import merge_csv_files


def _rows(cells):
    text = "Period,Clock,Team,Cap,Event,Result,Goalkeeper\n" + "".join(
        f"1,{7 - i}:00,A,4,Shot,{r},{g}\n" for i, (r, g) in enumerate(cells))
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    return [(e['issue'], e['gardienne'], e['joueur2']) for e in parsed], errors


def test_goalkeeper_and_assist_caps_in_the_issue_cell_are_read():
    parsed, errors = _rows([("Saved by 1", ""), ("Saved (GK 13)", ""), ("Arrêt par 1", ""), ("Saved by GK 7", ""),
                            ("Saved by 1", "1"), ("Goal (assist 5)", ""), ("But (passe décisive 9)", "")])
    assert not errors, errors
    assert parsed == [('arret', '1', ''), ('arret', '13', ''), ('arret', '1', ''), ('arret', '7', ''), ('arret', '1', ''),
                      ('but', '', '5'), ('but', '', '9')]


def test_uncertain_or_contradictory_caps_are_refused():
    parsed, errors = _rows([("Saved by 7", ""), ("Saved by 1", "13"), ("Goal (assist 4)", "")])
    assert parsed == [] and len(errors) == 3, (parsed, errors)
