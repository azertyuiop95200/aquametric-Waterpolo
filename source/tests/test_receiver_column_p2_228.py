"""P2-228 : colonne « Receveuse » / « Receiver » d'un export de passes : avant, listée « non lue » (passes reçues et
réseau de passes perdus, « Aucune liaison mesurée »). Lue comme joueur2 seulement sur les lignes « passe » ; sur un tir
elle n'est jamais prise pour la passeuse décisive."""
from analytics.app_bridge import merge_csv_files
from analytics.events import load_events


def _load(text):
    conflicts = []
    merged, _, errors, _ = merge_csv_files([("passes.csv", text)], conflicts=conflicts)
    events, _ = load_events(merged)
    return events, errors, conflicts


def test_receiver_column_feeds_pass_receptions():
    for header in ("receveuse", "Receveur", "Receiver", "pass receiver"):
        text = (f"periode,chrono,equipe,joueur,type,issue,{header}\n"
                "1,7:30,A,4,passe,reussie,9\n1,7:20,A,9,passe,ratee,5\n1,7:10,A,5,tir,but,4\n")
        events, errors, conflicts = _load(text)
        assert not errors, header
        passes = [e for e in events if e["type"] == "passe"]
        assert [e["joueur2"] for e in passes] == ["9", "5"], header
        shot = next(e for e in events if e["type"] == "tir")
        assert shot["joueur2"] == "", header  # jamais une passe décisive inventée
        assert not any(header.lower() in c.lower() for c in conflicts if c.startswith("colonnes non lues")), header


def test_assist_and_receiver_columns_are_both_read():
    text = ("periode,chrono,equipe,joueur,type,issue,passeuse,receveuse\n"
            "1,7:10,A,5,tir,but,4,\n1,7:00,A,4,passe,reussie,,9\n1,6:50,A,6,tir,arret,,3\n")
    events, errors, conflicts = _load(text)
    assert not errors
    shots = [e for e in events if e["type"] == "tir"]
    assert [e["joueur2"] for e in shots] == ["4", ""]  # receveuse d'un tir jamais prise pour une passeuse décisive
    assert next(e for e in events if e["type"] == "passe")["joueur2"] == "9"
    assert not any("receveuse" in c for c in conflicts if c.startswith("colonnes non lues"))


def test_contradictory_receiver_on_a_pass_is_rejected():
    text = ("periode,chrono,equipe,joueur,type,issue,passeuse,receveuse\n"
            "1,7:00,A,4,passe,reussie,8,9\n1,6:50,A,6,tir,but,4,\n")
    events, errors, conflicts = _load(text)
    assert errors and any("receveuse de la passe" in str(err) for err in errors)
    assert not any(e["type"] == "passe" for e in events)
