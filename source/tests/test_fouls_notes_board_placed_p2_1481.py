"""P2-1481 : comme P2-1480 pour les autres listes de la page Statistiques ayant une colonne Vidéo : « Exclusions et
penalties concédés » et « Actions annotées ». Une ligne codée sans instant vidéo est liée (« ≈ ▶ m:ss », fenêtre écrite,
« à vérifier ») au premier instant où le tableau lu affiche sa période et son chrono ; sinon « – » comme avant.
"""
from analytics.cli import generate_report

READINGS = [(float(s), 1, 480 - s) for s in range(0, 61, 4)]   # chrono qui tourne de 8:00
CSV = ("periode,chrono,equipe,joueur,type,issue,joueur2,note,video_s\n"
       "1,7:45,A,7,exclusion,,4,brutalité,\n"     # vers 15 s
       "1,7:20,B,4,exclusion,,7,,33\n"            # instant codé : gardé
       "2,6:00,B,5,exclusion,,8,,\n"              # Q2 jamais lue : rien
       "1,7:30,A,9,perte,,,mauvaise passe,\n")    # action annotée, vers 30 s
LINK = "/matches/1#t="


def _section(html, start, end="</table>"):
    return html.split(start, 1)[1].split(end, 1)[0]


def test_fautes_et_actions_annotees_situees_d_apres_le_tableau():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"),
                                   meta={"video_link": LINK, "lectures_tableau": READINGS})
    assert not errors, errors
    rows = _section(html, "Provoquée par</th>").split("<tr>")[1:]
    assert len(rows) == 3
    assert any('href="/matches/1#t=14"' in r and "≈ ▶ 0:14" in r and "chrono lu au tableau" in r for r in rows)
    assert any("▶ 0:33" in r and "≈" not in r for r in rows)
    assert any("P2 06:00" in r and "≈" not in r and "▶" not in r for r in rows)
    notes = _section(html, 'id="annotees"')
    assert "mauvaise passe" in notes and 'href="/matches/1#t=29"' in notes and "≈ ▶ 0:29" in notes


def test_rien_sans_lectures():
    html, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"video_link": LINK})
    assert "≈ ▶" not in html and "chrono lu au tableau" not in html
