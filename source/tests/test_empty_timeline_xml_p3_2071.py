"""P3-2071 (sonde 647 `sonde_deux_fichiers.py --chevauchement --chevauchement-variante seul2`) : « Partie1.xml » exporté sans
aucune action (rien codé dans cette partie) était refusé « colonnes obligatoires absentes : periode, chrono, equipe, type —
export XML : ajouter des groupes de libellés « Period » et « Clock » … », consigne trompeuse : le fichier est vide."""
from analytics.app_bridge import merge_csv_files, team_aliases
from analytics.timeline_xml import is_empty_timeline_xml

EMPTY = (b'<?xml version="1.0" encoding="utf-8"?>\n<file><SESSION_INFO><start_time>x</start_time></SESSION_INFO>'
         b'<ALL_INSTANCES></ALL_INSTANCES><ROWS></ROWS></file>')
ONE = (b'<?xml version="1.0" encoding="utf-8"?>\n<file><ALL_INSTANCES><instance><ID>1</ID><start>50</start><end>52</end>'
       b'<code>Shot</code><label><group>Period</group><text>Q1</text></label><label><group>Clock</group><text>1:00</text>'
       b'</label><label><group>Team</group><text>Lille</text></label><label><group>Player</group><text>9</text></label>'
       b'<label><group>Result</group><text>Goal</text></label></instance></ALL_INSTANCES></file>')


def test_detection():
    assert is_empty_timeline_xml(EMPTY)
    assert not is_empty_timeline_xml(ONE)
    assert not is_empty_timeline_xml(b"periode,chrono,equipe,type\n1,7:00,A,tir\n")
    assert not is_empty_timeline_xml(b"<html><body>x</body></html>")


def test_fichier_vide_dit_vide_et_autre_fichier_importe():
    _text, parsed, errors, _dup = merge_csv_files([("Partie1.xml", EMPTY), ("Partie2.xml", ONE)],
                                                  aliases=team_aliases("Granville", "Lille"))
    msg = " | ".join(errors)
    assert "Partie1.xml : aucune action (<instance>) dans ce fichier XML : timeline exportée vide" in msg, msg
    assert "colonnes obligatoires absentes" not in msg and "Period" not in msg, msg
    assert len(parsed) == 1, parsed
