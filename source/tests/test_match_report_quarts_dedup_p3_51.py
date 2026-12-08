"""P3-51 : deux pistes du même numéro dans une partie -> la partie n'est citée qu'une fois pour la joueuse."""
from match_report import consolidate


def _p(num, pres, dist):
    return {"equipe": "Jaunes", "numero": num, "temps_presence_s": pres, "distance_m": dist, "vitesse_max_ms": 1.8,
            "nb_sprints_>2ms": 0, "temps_possession_s": 1.0}


def test_same_number_two_tracks_same_quarter_listed_once():
    res = {"duree_s": 480, "ballon_detecte_pct": 80.0, "joueuses": [_p(7, 200, 250), _p(7, 150, 180)],
           "possession_equipes": {}}
    q1 = {"label": "Q1", "status": "done", "duration_s": 480, "resume": res, "events": []}
    d = consolidate([q1], {"A": "Jaunes", "B": "Bleus"})
    n7 = next(p for p in d["players"] if p["numero"] == 7)
    assert n7["quarts"] == ["Q1"] and n7["distance_m"] == 430
