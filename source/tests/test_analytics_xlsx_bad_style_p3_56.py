"""P3-56 : attribut de style malformé (« s="x" », « numFmtId="abc" ») dans un classeur Excel d'un générateur tiers.

Avant : le classeur entier était refusé avec le message Python anglais « invalid literal for int() with base 10 »."""
import io
import zipfile

from analytics.xlsx_import import xlsx_sheets

NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


def _book(style_attr, fmt_attr='numFmtId="21"'):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/styles.xml", f'<styleSheet {NS}><numFmts><numFmt numFmtId="zz" formatCode="mm:ss"/></numFmts>'
                                    f'<cellXfs><xf numFmtId="0"/><xf {fmt_attr}/></cellXfs></styleSheet>')
        head = "".join(f'<c r="{chr(65 + i)}1" t="inlineStr"><is><t>{h}</t></is></c>'
                       for i, h in enumerate(["periode", "chrono", "equipe", "joueuse", "action"]))
        row = (f'<c r="A2" {style_attr}><v>1</v></c><c r="B2" s="1"><v>{330 / 86400}</v></c>'
               + "".join(f'<c r="{c}2" t="inlineStr"><is><t>{v}</t></is></c>' for c, v in zip("CDE", ["A", "7", "but"])))
        z.writestr("xl/worksheets/sheet1.xml",
                   f'<worksheet {NS}><sheetData><row>{head}</row><row>{row}</row></sheetData></worksheet>')
    return buf.getvalue()


def test_malformed_cell_style_is_ignored_not_fatal():
    for attr in ('s="x"', 's="1.5"', 's=""'):
        text = xlsx_sheets(_book(attr))[0][1]
        assert text.splitlines()[1] == "1,05:30,A,7,but"


def test_malformed_number_format_id_is_ignored():
    text = xlsx_sheets(_book('s="0"', fmt_attr='numFmtId="abc"'))[0][1]
    assert text.splitlines()[1].startswith("1,")
