import zlib

from tracking3d.pdf_texte import pdf_text


def _pdf(content: bytes) -> bytes:
    st = zlib.compress(content)
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(st) + st + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = b"%PDF-1.4\n"
    for i, o in enumerate(objs, 1):
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    return out + b"trailer << /Root 1 0 R >>\n%%EOF"


def test_lignes_et_colonnes():
    c = (b"BT /F1 10 Tf 1 0 0 1 50 700 Tm (1re p\\351riode) Tj ET\n"
         b"BT /F1 10 Tf 1 0 0 1 50 680 Tm (07:38) Tj 1 0 0 1 120 680 Tm [(CNM) -300 (n\\2605)] TJ 1 0 0 1 300 680 Tm (But) Tj ET\n"
         b"BT /F1 10 Tf 1 0 0 1 50 660 Tm (/URI) Tj ET")
    t, _ = pdf_text(_pdf(c))
    lines = [l for l in t.splitlines() if l.strip()]
    assert lines[0] == "1re période"
    assert lines[1].startswith("07:38") and "CNM n°5" in lines[1] and lines[1].rstrip().endswith("But")
