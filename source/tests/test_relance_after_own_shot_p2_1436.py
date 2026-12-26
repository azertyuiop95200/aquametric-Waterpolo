"""P2-1436 : une relance codée pour l'équipe qui vient de tirer (≤ 3 s après son tir arrêté / hors cadre / marqué), sans
relance adverse à cet instant, n'était pas signalée (équipe inversée probable). Rien n'est inversé."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
HEAD = "periode,chrono,equipe,joueur,type,issue,situation,gardienne\n"
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,1\n{p},7:00,B,4,tir,hors_cadre,jeu_place,\n" for p in (1, 2, 3, 4))
KEY = "pour l'équipe qui vient de tirer"


def _msgs(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", (HEAD + BASE + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return [m for m in checks(events, names=NAMES) if KEY in m]


def test_relance_by_shooting_team_flagged():
    msgs = _msgs("1,5:00,A,5,tir,arret,jeu_place,1\n1,4:59,A,1,relance,reussie,,\n")
    assert len(msgs) == 1 and msgs[0].startswith("1 relance codée pour l'équipe qui vient de tirer (1re : Nice #1 à P1 04:59, juste après son tir "
                                                 "#5 « Arrêt » à P1 05:00)"), msgs
    assert "inversée" in msgs[0] and "à vérifier" in msgs[0]
    msgs = _msgs("1,5:00,A,5,tir,but,jeu_place,\n1,4:58,A,1,relance,reussie,,\n2,3:00,B,6,tir,hors_cadre,jeu_place,\n2,2:57,B,13,relance,ratee,,\n")
    assert len(msgs) == 1 and msgs[0].startswith("2 relances codées"), msgs


def test_consistent_relances_not_flagged():
    assert not _msgs("1,5:00,A,5,tir,arret,jeu_place,1\n1,4:58,B,1,relance,reussie,,\n")  # gardienne adverse : normal
    assert not _msgs("1,5:00,A,5,tir,contre,jeu_place,\n1,4:59,A,1,relance,reussie,,\n")  # tir contré : ballon disputé
    assert not _msgs("1,5:00,A,5,tir,arret,jeu_place,1\n1,4:56,A,1,relance,reussie,,\n")  # 4 s : pas sûr
    # Relances des deux équipes à cet instant (une des deux est juste) : rien ici.
    assert not _msgs("1,5:00,A,5,tir,arret,jeu_place,1\n1,4:59,A,1,relance,reussie,,\n1,4:59,B,1,relance,reussie,,\n")
