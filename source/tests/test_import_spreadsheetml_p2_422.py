"""P2-422 : « Classeur XML 2003 » d'Excel (SpreadsheetML), enregistré en .xml ou renommé .xls par des exports.

Avant : en .xml, refusé comme timeline illisible ; en .xls, refusé (P2-420). Lu maintenant comme un classeur :
feuilles visibles, feuille masquée signalée, cases heure (DateTime) converties, lignes / cases sautées (ss:Index)."""
import pytest

from analytics.app_bridge import merge_csv_files
from analytics.xlsx_import import is_spreadsheetml, is_workbook, xlsx_sheets

XML = """<?xml version="1.0"?>
<?mso-application progid="Excel.Sheet"?>
<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:o="urn:schemas-microsoft-com:office:office"
 xmlns:x="urn:schemas-microsoft-com:office:excel" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">
 <Styles><Style ss:ID="t"><NumberFormat ss:Format="mm:ss"/></Style><Style ss:ID="hm"><NumberFormat ss:Format="Short Time"/></Style></Styles>
 <Worksheet ss:Name="Q1"><Table>
  <Row><Cell ss:MergeAcross="5"><Data ss:Type="String">Lyon - Nice</Data></Cell></Row>
  <Row><Cell><Data ss:Type="String">Période</Data></Cell><Cell><Data ss:Type="String">Chrono</Data></Cell><Cell><Data ss:Type="String">Équipe</Data></Cell><Cell><Data ss:Type="String">Joueur</Data></Cell><Cell><Data ss:Type="String">Type</Data></Cell><Cell><Data ss:Type="String">Issue</Data></Cell></Row>
  <Row><Cell><Data ss:Type="Number">1</Data></Cell><Cell ss:StyleID="t"><Data ss:Type="DateTime">1899-12-31T00:07:30.000</Data></Cell><Cell><Data ss:Type="String">A</Data></Cell><Cell><Data ss:Type="String">7 Léa Hébert</Data></Cell><Cell><Data ss:Type="String">tir</Data></Cell><Cell><Data ss:Type="String">but</Data></Cell></Row>
  <Row ss:Index="5"><Cell><Data ss:Type="Number">1</Data></Cell><Cell ss:StyleID="hm"><Data ss:Type="DateTime">1899-12-31T00:05:00.000</Data></Cell><Cell><Data ss:Type="String">B</Data></Cell><Cell ss:Index="5"><Data ss:Type="String">tir</Data></Cell><Cell><Data ss:Type="String">arrêt</Data></Cell></Row>
 </Table></Worksheet>
 <Worksheet ss:Name="Listes"><Table><Row><Cell><Data ss:Type="String">periode</Data></Cell><Cell><Data ss:Type="String">chrono</Data></Cell><Cell><Data ss:Type="String">equipe</Data></Cell><Cell><Data ss:Type="String">type</Data></Cell></Row><Row><Cell><Data ss:Type="Number">1</Data></Cell><Cell><Data ss:Type="String">7:00</Data></Cell><Cell><Data ss:Type="String">A</Data></Cell><Cell><Data ss:Type="String">tir</Data></Cell></Row></Table>
  <WorksheetOptions xmlns="urn:schemas-microsoft-com:office:excel"><Visible>SheetHidden</Visible></WorksheetOptions></Worksheet>
</Workbook>"""


def test_spreadsheetml_sheets_hidden_and_times():
    raw = XML.encode()
    assert is_spreadsheetml(raw) and is_workbook(raw)
    hidden = []
    sheets = xlsx_sheets(raw, hidden=hidden)
    assert [n for n, _ in sheets] == ["Q1"] and hidden == ["Listes"]
    lines = sheets[0][1].splitlines()
    assert lines[2] == "1,07:30,A,7 Léa Hébert,tir,but"  # DateTime mm:ss -> chrono
    assert lines[3] == ",,,,,"  # ligne 4 absente (ss:Index="5") : numéros de ligne conservés
    assert lines[4] == "1,00:05,B,,tir,arrêt"  # « Short Time » (h:mm) = m:ss saisi (P1-111) ; ss:Index de case


@pytest.mark.parametrize("name", ["export.xls", "classeur.xml"])
def test_spreadsheetml_merged(name):
    _, parsed, errors, _ = merge_csv_files([(name, XML.encode())])
    assert len(errors) == 1 and "Listes : feuille masquée non lue" in errors[0]
    assert [(e["chrono"], e["equipe"], e["issue"]) for e in parsed] == [(450.0, "A", "but"), (5.0, "B", "arret")]
    assert parsed[0]["nom"] == "Léa Hébert"


def test_entities_refused_and_broken_xml_explained():
    bomb = XML.replace('<?xml version="1.0"?>', '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]>').encode()
    with pytest.raises(ValueError, match="DOCTYPE"):
        xlsx_sheets(bomb)
    with pytest.raises(ValueError, match="illisible"):
        xlsx_sheets(XML[:600].encode())


def test_non_excel_xml_not_taken_for_a_workbook():
    assert not is_spreadsheetml(b'<?xml version="1.0"?><file><ALL_INSTANCES></ALL_INSTANCES></file>')
