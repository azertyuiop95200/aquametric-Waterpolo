"""P3-379 : un fichier qui ne donne que le NOM de la joueuse (colonne joueur = « Dupont ») affichait « #Dupont » dans le
rapport, comme un numéro de bonnet. Le « # » reste devant les vrais bonnets."""
from analytics.app_bridge import merge_csv_files
from analytics.events import compute, load_events
from analytics.report import _hash, build


def _report(text):
    merged, _, errors, _ = merge_csv_files([("m.csv", text)], conflicts=[])
    assert not errors, errors
    events, _ = load_events(merged)
    return build(compute(events), events=events)


def test_name_only_player_has_no_hash():
    html = _report("periode,chrono,equipe,joueur,type,issue,passeuse\n1,7:00,A,Dupont,tir,but,Martin\n"
                   "1,6:00,A,Martin,tir,arret,\n1,5:00,B,7,tir,but,\n1,4:00,A,Dupont,exclusion,,\n")
    assert "#Dupont" not in html and "#Martin" not in html
    assert "Dupont" in html and "Martin" in html
    assert "#7" in html  # bonnet numérique inchangé


def test_hash_only_for_cap_numbers():
    assert _hash("7") == "#" and _hash("12") == "#" and _hash("?") == "#"
    assert _hash("Dupont") == "" and _hash("") == "" and _hash(None) == ""
