"""P3-380 (suite de P3-379) : un fichier qui ne donne que le NOM de la joueuse produisait « #Dupont » dans les messages
de contrôle (cohérence du codage, feuille de match). Le « # » reste devant les vrais numéros de bonnet."""
from analytics.app_bridge import merge_csv_files
from analytics.box_score import parse_files
from analytics.consistency import checks
from analytics.events import cap_ref, load_events


def _events(text):
    merged, _, errors, _ = merge_csv_files([("m.csv", text)], conflicts=[])
    assert not errors, errors
    events, _ = load_events(merged)
    return events


def test_cap_ref():
    assert cap_ref("7") == "#7" and cap_ref("?") == "#?" and cap_ref(12) == "#12"
    assert cap_ref("Dupont") == "Dupont" and cap_ref("") == "" and cap_ref(None) == ""


def test_name_only_player_in_consistency_messages():
    rows = ["periode,chrono,equipe,joueur,type,issue"]
    for i, clock in enumerate(("7:00", "6:00", "5:00")):
        rows.append(f"1,{clock},A,Dupont,exclusion,")
    rows.append("2,7:00,A,Dupont,tir,but")
    rows.append("2,6:00,B,7,exclusion,")
    rows.append("2,5:00,B,7,exclusion,")
    rows.append("2,4:00,B,7,exclusion,")
    rows.append("3,7:00,B,7,tir,arret")
    issues = checks(_events("\n".join(rows) + "\n"))
    text = " ".join(issues)
    assert "3e faute personnelle" in text, issues
    assert "#Dupont" not in text and "Dupont" in text
    assert "#7" in text  # bonnet numérique inchangé


def test_name_only_player_in_box_score_duplicate_message():
    sheet = "equipe,joueur,buts,tirs\nA,Dupont,2,4\nA,Dupont,1,3\nA,7,1,1\n"
    _, errors = parse_files([("feuille.csv", sheet)])
    text = " ".join(errors)
    assert "déjà présente" in text, errors
    assert "#Dupont" not in text and "Dupont" in text
