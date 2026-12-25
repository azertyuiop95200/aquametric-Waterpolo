"""P2-1440 : même action (perte, interception, faute, passe…) codée deux fois à l'identique au même instant dans un même
fichier : gardée et comptée deux fois sans rien dire (les doublons entre fichiers sont, eux, ignorés). Signalé seulement."""
from analytics.app_bridge import merge_csv_files
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
HEAD = "periode,chrono,equipe,joueur,type,issue,situation,gardienne,joueur2\n"
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,1,\n{p},7:00,B,4,tir,hors_cadre,jeu_place,,\n" for p in (1, 2, 3, 4))
KEY = "en double à l'identique au même instant"


def _msgs(body, base=BASE):
    text, rows, errors, _ = merge_csv_files([("m.csv", (HEAD + base + body).encode())])
    assert not errors, errors
    events, errors = load_events(text)
    assert not errors, errors
    return [m for m in checks(events, names=NAMES) if KEY in m], events


def test_identical_duplicate_flagged_and_kept():
    msgs, events = _msgs("1,5:00,A,5,perte,,,,\n1,5:00,A,5,perte,,,,\n")
    assert msgs == ["1 action codée en double à l'identique au même instant (1re : perte de balle #5 de Nice à P1 05:00) — doublon "
                    "probable (deux clics, ligne copiée) : comptée plusieurs fois dans les statistiques (pertes, interceptions, fautes, "
                    "passes…), garder une seule ligne, à vérifier."], msgs
    assert sum(e['type'] == 'perte' for e in events) == 2  # rien n'est retiré
    msgs, _ = _msgs("1,5:00,A,5,passe,reussie,,,6\n" * 3 + "2,3:00,B,,temps_mort,,,,\n" * 2)
    assert len(msgs) == 1 and msgs[0].startswith("3 actions codées") and "passe « réussie » #5 de Nice à P1 05:00, 3 fois" in msgs[0], msgs
    for row in ("1,5:00,B,9,interception,,,,\n", "1,5:00,A,5,faute,,,,7\n", "1,5:00,A,1,relance,ratee,,,\n",
                "1,5:00,B,8,duel,gagne,,,\n", "1,5:00,A,,possession,perte,,,\n", "1,5:00,B,6,contre,,,,\n"):
        assert len(_msgs(row * 2)[0]) == 1, row


def test_distinct_actions_not_flagged():
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,5:00,A,6,perte,,,,\n")[0]  # bonnets différents
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,4:59,A,5,perte,,,,\n")[0]  # instants différents
    assert not _msgs("1,5:00,A,5,passe,reussie,,,6\n1,5:00,A,5,passe,reussie,,,7\n")[0]  # receveuses différentes
    assert not _msgs("1,5:00,A,8,duel,gagne,,,\n1,5:00,A,8,duel,perdu,,,\n")[0]  # issues différentes
    assert not _msgs("1,5:00,A,5,perte,,,,\n2,5:00,A,5,perte,,,,\n")[0]  # autre période
    # Doublon entre DEUX fichiers : déjà ignoré à l'import, rien à signaler.
    text, _, errors, _ = merge_csv_files([("a.csv", (HEAD + BASE + "1,5:00,A,5,perte,,,,\n").encode()),
                                          ("b.csv", (HEAD + "1,5:00,A,5,perte,,,,\n").encode())])
    events, _ = load_events(text)
    assert not [m for m in checks(events, names=NAMES) if KEY in m]
    # Instants non saisis (presque tout au même instant) : le contrôle 4' le dit déjà, pas de doublon signalé.
    same = "".join("1,8:00,A,5,perte,,,,\n" for _ in range(6)) + "1,8:00,B,4,tir,arret,jeu_place,1,\n"
    assert not _msgs(same, base="")[0]
