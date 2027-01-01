"""P3-2470 : un temps mort codé avec un bonnet (« 1,06:40,A,9,temps_mort ») était affiché « Rouen 9 » dans la
chronologie codée et la chronologie unifiée (page résultat, rapport exporté), comme si la joueuse n°9 l'avait demandé :
un temps mort est demandé par l'entraîneur·e (action d'équipe). Le numéro codé reste dit, non attribué."""
from analytics.app_bridge import coding_summary

CSV = ("periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n1,06:40,A,9,temps_mort,\n"
       "1,06:00,B,5,tir,arret\n2,04:00,B,,temps_mort,\n")


def test_timeout_not_attributed_to_cap():
    tl = coding_summary(CSV, names={"A": "Rouen", "B": "Nice"})["timeline"]
    to = [e for e in tl if e["type"] == "temps_mort"]
    assert to[0]["joueur"] == "" and to[0]["equipe"] == "A"
    assert to[0]["issue_label"] == "action d'équipe (n° 9 codé, non attribué)"
    assert to[1]["joueur"] == "" and "n°" not in (to[1]["issue_label"] or "")
    shot = [e for e in tl if e["type"] == "tir"][0]
    assert shot["joueur"] == "4"


def test_unified_timeline_who_empty():
    from services.unified_timeline import unified_timeline
    tl = coding_summary(CSV, names={"A": "Rouen", "B": "Nice"})["timeline"]
    rows = unified_timeline(coded=tl, names={"A": "Rouen", "B": "Nice"})["rows"]
    to = [r for r in rows if r["action"] == "temps_mort"][0]
    assert to["who"] == "" and to["team"] == "Rouen" and "n° 9 codé, non attribué" in to["detail"]
