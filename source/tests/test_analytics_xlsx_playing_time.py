"""P1-146 : temps de jeu d'une feuille de totaux Excel saisi « 24:35 » dans une case au format heure.

Avant : la fraction de jour brute (1,024 ou 0,017) était lue comme 1 ou 0,02 minute de jeu."""
import io
import zipfile

from analytics import box_score
from analytics.xlsx_import import _playing_time, xlsx_sheets

NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


def _book(rows, fmt_id):
    """Classeur minimal ; une cellule ('t', valeur) porte le style heure ``fmt_id`` (164 = « mm:ss » personnalisé)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/styles.xml", f'<?xml version="1.0"?><styleSheet {NS}><numFmts count="1"><numFmt numFmtId="164" '
                                    f'formatCode="mm:ss"/></numFmts><cellXfs count="2"><xf numFmtId="0"/>'
                                    f'<xf numFmtId="{fmt_id}"/></cellXfs></styleSheet>')
        body = ""
        for r, row in enumerate(rows):
            cells = ""
            for c, v in enumerate(row):
                ref = f"{chr(65 + c)}{r + 1}"
                if isinstance(v, tuple):
                    cells += f'<c r="{ref}" s="1"><v>{v[1]}</v></c>'
                elif isinstance(v, (int, float)):
                    cells += f'<c r="{ref}"><v>{v}</v></c>'
                else:
                    cells += f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
            body += f'<row r="{r + 1}">{cells}</row>'
        z.writestr("xl/worksheets/sheet1.xml", f'<?xml version="1.0"?><worksheet {NS}><sheetData>{body}</sheetData></worksheet>')
    return buf.getvalue()


def test_playing_time_typed_min_s_in_a_time_cell_is_read_in_minutes():
    cases = [(20, (24 * 60 + 35) / 1440),    # « h:mm » : Excel a lu 24 h 35
             (46, (24 * 60 + 35) / 1440),    # « [h]:mm:ss » : idem, affiché 24:35:00
             (164, (24 * 60 + 35) / 86400)]  # « mm:ss » : vraie durée de 24 min 35 s
    for fmt_id, value in cases:
        raw = _book([["equipe", "Cap", "Goals", "MIN"], ["A", 4, 2, ("t", value)]], fmt_id)
        rows, errors = box_score.parse_files(xlsx_sheets(raw))
        assert not errors and rows[0]['minutes'] == 24.58, (fmt_id, rows, errors)


def test_playing_time_conversion_rules():
    assert _playing_time(32 * 60 / 86400) == "32:00"           # durée réelle de 32 min
    assert _playing_time(5.5 / 24, hours_minutes=True) == "5:30"  # « 5:30 » affiché h:mm = 5 min 30 s
    assert _playing_time(45 / 86400) == "0:45"
