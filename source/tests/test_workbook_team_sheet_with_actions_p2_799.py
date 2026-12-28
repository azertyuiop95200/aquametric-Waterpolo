"""P2-799 : classeur Excel « Actions » + « Équipes » (tableau de totaux par équipe dans une feuille du même classeur).
Avant : la feuille d'équipes ne servait qu'au contrôle du score puis disparaissait sans un mot (le même tableau dans un
CSV séparé est enregistré depuis P2-794). Maintenant enregistrée telle quelle et comparée au codage."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _xlsx(sheets):
    """Classeur .xlsx minimal (chaînes en ligne), sans dépendance externe."""
    def col(i):
        return chr(ord("A") + i)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
                   'content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
                   'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/'
                   'xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.'
                   'main+xml"/>' + "".join(
                       f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" ContentType="application/vnd.openxml'
                       'formats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(len(sheets)))
                   + "</Types>")
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.'
                   'openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.'
                   'openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   '</Relationships>')
        z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.'
                   'openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/'
                   'officeDocument/2006/relationships"><sheets>' + "".join(
                       f'<sheet name="{n}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, (n, _) in enumerate(sheets))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http:'
                   '//schemas.openxmlformats.org/package/2006/relationships">' + "".join(
                       f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                       f'relationships/worksheet" Target="worksheets/sheet{i + 1}.xml"/>' for i in range(len(sheets)))
                   + "</Relationships>")
        for i, (_, rows) in enumerate(sheets):
            body = ""
            for r, row in enumerate(rows, 1):
                cells = ""
                for c, v in enumerate(row):
                    ref = f"{col(c)}{r}"
                    if isinstance(v, int):
                        cells += f'<c r="{ref}"><v>{v}</v></c>'
                    elif v != "":
                        cells += f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
                body += f'<row r="{r}">{cells}</row>'
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns='
                       '"http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + body
                       + "</sheetData></worksheet>")
    return buf.getvalue()


HEAD = ["periode", "chrono", "equipe", "joueur", "type", "issue"]
ACTIONS = [HEAD] + [r for q in (1, 2) for r in ([q, "07:00", "A", 4, "tir", "but"], [q, "06:30", "B", 7, "tir", "arret"],
                                                  [q, "05:00", "B", 5, "exclusion", ""])]


def _import(sheets):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2799-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("match.xlsx", _xlsx(sheets), "application/octet-stream"))],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, client.get(r.headers["location"]).text


def test_team_sheet_of_the_workbook_kept_and_compared():
    _, html = _import([("Actions", ACTIONS),
                       ("Equipes", [["Statistique", "Rouen", "Nice"], ["Buts", 2, 0], ["Tirs", 2, 5],
                                    ["Exclusions", 0, 2]])])
    assert "match.xlsx › Equipes : tableau de totaux par équipe enregistré tel quel (score 2 – 0)" in html
    sec = html[html.index('id="tableauEquipes"'):]
    sec = sec[:sec.index("</section>")]
    assert "Tirs : Nice 5 dans le tableau, 2 codés" in sec  # écart dit, rien corrigé
    assert "Exclusions commises" not in sec[sec.index('id="tableauEquipesEcarts"'):]  # 2 = 2 : pas d'écart


def test_workbook_team_sheet_with_other_score_still_checked():
    _, html = _import([("Actions", ACTIONS), ("Bilan", [["Statistique", "Rouen", "Nice"], ["Buts", 3, 0]])])
    assert "match.xlsx › Bilan : tableau de totaux par équipe enregistré tel quel (score 3 – 0)" in html
    assert "match.xlsx › Bilan : feuille de totaux par équipe (pas ajoutée aux actions" in html  # contrôle du score conservé


def test_workbook_without_team_sheet_unchanged():
    _, html = _import([("Q1", [r[1:] for r in ACTIONS[:4]]), ("Q2", [ACTIONS[0][1:]] + [r[1:] for r in ACTIONS[4:]])])
    assert 'id="tableauEquipes"' not in html and "tableau de totaux par équipe" not in html


def _period_book(names, goals):
    acts = [HEAD] + [r for q in range(1, 5) for r in ([q, "07:00", "A", 4, "tir", "but"], [q, "06:30", "B", 7, "tir", "arret"])]
    return [("Actions", acts)] + [(n, [["Statistique", "Rouen", "Nice"], ["Buts", g, 0]]) for n, g in zip(names, goals)]


def test_p2_801_period_sheets_named_q1_q4_summed():
    """P2-801 : feuilles d'équipes « Q1 »…« Q4 » d'un classeur : période lue dans le nom (strict, comme les feuilles
    d'actions), additionnées, chacune contrôlée contre les buts codés de sa période."""
    _, html = _import(_period_book(["Q1", "Q2", "Q3", "Q4"], [1, 2, 1, 1]))
    assert "tableau de totaux par équipe enregistré tel quel (score 5 – 0)" in html
    sec = html[html.index('id="tableauEquipes"'):]
    assert "P1 1 – 0 · P2 2 – 0 · P3 1 – 0 · P4 1 – 0" in sec[:sec.index("</section>")]
    # Q2 : 2 buts au tableau, 1 codé en P2 -> écart dit pour cette période seulement
    assert ("match.xlsx › Q2 : tableau de totaux par équipe déclaré P2 — buts du tableau Rouen 2 – 0 Nice, buts codés en "
            "P2 Rouen 1 – 0 Nice") in html  # P3-1561 : noms des équipes
    assert "match.xlsx › Q1 : tableau de totaux par équipe déclaré" not in html


def test_p2_801_ambiguous_sheet_names_not_summed_and_told_how():
    _, html = _import(_period_book(["Equipes P1", "Equipes P2", "Equipes P3", "Equipes P4"], [1, 2, 1, 1]))
    assert 'id="tableauEquipes"' not in html
    assert "Classeur : nommer chaque feuille d&#x27;équipes Q1, Q2, Q3, Q4 (période lue dans le nom)" in html
