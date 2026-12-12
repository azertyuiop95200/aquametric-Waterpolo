"""P2-231 : zone de tir écrite dans un fichier importé (« Centre », « Aile gauche », « Zone 4 ») : avant, « colonne non
lue » et « Tirs non localisés ». Comptée telle quelle (jamais convertie en position x/y), penalties exclus ; une zone
présente dans un seul des deux fichiers complète la même action au lieu de la compter deux fois."""
from analytics.app_bridge import merge_csv_files
from analytics.cli import generate_report
from analytics.events import load_events

CSV = ("periode,chrono,equipe,joueur,type,issue,situation,Zone de tir\n"
       "1,7:00,A,4,tir,but,,Centre\n1,6:00,A,5,tir,arret,,centre\n1,5:00,A,6,tir,hors_cadre,,Aile gauche\n"
       "1,4:00,A,4,tir,but,penalty,Centre\n1,3:00,A,8,tir,but,,\n1,2:00,B,3,tir,arret,,\n")


def test_zone_column_is_read_and_reported():
    conflicts = []
    merged, _, errors, _ = merge_csv_files([("m.csv", CSV)], conflicts=conflicts)
    assert not errors
    assert not any("Zone de tir" in c for c in conflicts if c.startswith("colonnes non lues"))
    events, _ = load_events(merged)
    assert [e["zone"] for e in events if e["equipe"] == "A"][:3] == ["Centre", "centre", "Aile gauche"]
    html, _ = generate_report(merged)
    table = html[html.index('class="coded-zones"'):]
    table = table[:table.index("</table>")]
    assert "<td>Centre</td><td>1/2</td>" in table  # casse ignorée, penalty exclu
    assert "<td>Aile gauche</td><td>0/1</td>" in table
    assert "3 tirs sur 4 hors penalty ; les autres sans zone" in html
    assert html.count('class="coded-zones"') == 1  # équipe B : aucune zone codée, aucun tableau


def test_zone_from_second_file_completes_the_same_shot():
    plain = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n"
    zoned = "periode,chrono,equipe,joueur,type,issue,zone\n1,7:00,A,4,tir,but,Centre\n"
    merged, _, errors, dup = merge_csv_files([("a.csv", plain), ("b.csv", zoned)], conflicts=[])
    events, _ = load_events(merged)
    assert not errors and dup == 1
    assert [(e["type"], e["zone"]) for e in events] == [("tir", "Centre")]



def test_single_zoned_shot_is_singular_p3_90():
    one = "periode,chrono,equipe,joueur,type,issue,zone\n1,7:00,A,4,tir,but,Centre\n1,6:00,A,5,tir,arret,\n"
    merged, _, errors, _ = merge_csv_files([("m.csv", one)])
    assert not errors
    html, _ = generate_report(merged)
    assert "(1 tir sur 2 hors penalty ; les autres sans zone)" in html and "1 tirs" not in html
