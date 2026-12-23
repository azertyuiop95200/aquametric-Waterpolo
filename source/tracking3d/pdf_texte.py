"""R116c : texte d'un PDF (feuille de match imprimée, résumé de stats), sans bibliothèque externe.

Lit les objets (y compris les flux d'objets), décompresse les flux (FlateDecode), traduit les codes des
polices par leur table ToUnicode (ou en Latin-1 sinon), puis exécute les opérateurs de texte (Tf, Tm, Td, TD,
T*, Tj, TJ, ', ", cm, q, Q) pour placer chaque morceau. Les morceaux sont regroupés en lignes (même hauteur),
rangés de gauche à droite ; un grand écart devient plusieurs espaces (colonnes), comme « pdftotext -layout »."""
from __future__ import annotations

import re
import zlib

_OBJ = re.compile(rb"(\d+)\s+(\d+)\s+obj\b")


def _inflate(data: bytes) -> bytes:
    for wbits in (15, -15):
        try:
            d = zlib.decompressobj(wbits)
            return d.decompress(data) + d.flush()
        except zlib.error:
            continue
    return b""


def _objects(pdf: bytes) -> dict[int, tuple[bytes, bytes | None]]:
    """{numéro: (dictionnaire, flux décompressé ou None)}"""
    objs = {}
    starts = [(m.start(), int(m.group(1)), m.end()) for m in _OBJ.finditer(pdf)]
    for k, (s, num, body0) in enumerate(starts):
        end = pdf.find(b"endobj", body0)
        if end < 0:
            end = starts[k + 1][0] if k + 1 < len(starts) else len(pdf)
        body = pdf[body0:end]
        stream = None
        m = re.search(rb"stream\r?\n", body)
        if m:
            head = body[:m.start()]
            raw = body[m.end():]
            e = raw.rfind(b"endstream")
            raw = raw[:e] if e >= 0 else raw
            stream = _inflate(raw) if b"FlateDecode" in head else raw
            body = head
        objs[num] = (body, stream)
    for num, (d, st) in list(objs.items()):          # flux d'objets (PDF 1.5+)
        if st and b"/ObjStm" in d:
            n = int(re.search(rb"/N\s+(\d+)", d).group(1)) if re.search(rb"/N\s+(\d+)", d) else 0
            first = int(re.search(rb"/First\s+(\d+)", d).group(1)) if re.search(rb"/First\s+(\d+)", d) else 0
            nums = [int(x) for x in st[:first].split()]
            pairs = list(zip(nums[0::2], nums[1::2]))[:n]
            for i, (on, off) in enumerate(pairs):
                a = first + off
                b = first + pairs[i + 1][1] if i + 1 < len(pairs) else len(st)
                objs.setdefault(on, (st[a:b], None))
    return objs


def _ref(d: bytes, key: bytes):
    m = re.search(rb"/" + key + rb"\s+(\d+)\s+\d+\s+R", d)
    return int(m.group(1)) if m else None


def _dict_at(d: bytes, key: bytes, objs) -> bytes:
    """Sous-dictionnaire « /Clé << … >> » ou « /Clé n 0 R »."""
    i = d.find(b"/" + key)
    if i < 0:
        return b""
    rest = d[i + len(key) + 1:].lstrip()
    m = re.match(rb"(\d+)\s+\d+\s+R", rest)
    if m:
        return objs.get(int(m.group(1)), (b"", None))[0]
    if rest.startswith(b"<<"):
        depth, j = 0, 0
        while j < len(rest) - 1:
            if rest[j:j + 2] == b"<<":
                depth += 1
                j += 2
                continue
            if rest[j:j + 2] == b">>":
                depth -= 1
                j += 2
                if depth == 0:
                    return rest[:j]
                continue
            j += 1
    return b""


def _cmap(data: bytes) -> tuple[dict, int]:
    """Table ToUnicode -> ({code: texte}, octets par code)."""
    out, nbytes = {}, 1
    m = re.search(rb"begincodespacerange\s*<([0-9A-Fa-f]+)>", data)
    if m:
        nbytes = max(1, len(m.group(1)) // 2)

    def u(h):
        b = bytes.fromhex(h.decode())
        try:
            return b.decode("utf-16-be")
        except UnicodeDecodeError:
            return ""
    for blk in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for a, b in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", blk):
            out[int(a, 16)] = u(b)
    for blk in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for a, b, rest in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(\[[^\]]*\]|<[0-9A-Fa-f]+>)", blk):
            lo, hi = int(a, 16), int(b, 16)
            if rest.startswith(b"["):
                for k, h in enumerate(re.findall(rb"<([0-9A-Fa-f]+)>", rest)):
                    out[lo + k] = u(h)
            else:
                base = bytes.fromhex(rest[1:-1].decode())
                for k in range(0, min(hi - lo, 65535) + 1):
                    bb = base[:-1] + bytes([(base[-1] + k) & 0xFF]) if base else b""
                    try:
                        out[lo + k] = bb.decode("utf-16-be")
                    except UnicodeDecodeError:
                        pass
    return out, nbytes


_TOK = re.compile(rb"\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]*>|\[|\]|/[^\s/\[\]()<>]+|[-+]?\d*\.?\d+|[A-Za-z'\"*]+|<<|>>")


def _literal(tok: bytes) -> bytes:
    s = tok[1:-1]
    out, i = bytearray(), 0
    esc = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12, ord("("): 40, ord(")"): 41, ord("\\"): 92}
    while i < len(s):
        c = s[i]
        if c == 92 and i + 1 < len(s):
            n = s[i + 1]
            if n in esc:
                out.append(esc[n])
                i += 2
                continue
            m = re.match(rb"[0-7]{1,3}", s[i + 1:i + 4])
            if m:
                out.append(int(m.group(0), 8) & 0xFF)
                i += 1 + len(m.group(0))
                continue
            i += 1
            continue
        out.append(c)
        i += 1
    return bytes(out)


def _mul(a, b):
    return (a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2],
            a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5])


def _page_items(content: bytes, fonts: dict):
    items = []
    ctm, stack = (1, 0, 0, 1, 0, 0), []
    tm = tlm = (1, 0, 0, 1, 0, 0)
    font, size, lead = None, 10.0, 0.0
    ops = []

    def show(raw: bytes):
        nonlocal tm
        cmap, nb = fonts.get(font, ({}, 1))
        if cmap:
            txt = "".join(cmap.get(int.from_bytes(raw[i:i + nb], "big"), "") for i in range(0, len(raw) - nb + 1, nb))
        else:
            txt = raw.decode("cp1252", "replace")
        m = _mul(tm, ctm)
        sc = (abs(m[3]) or abs(m[0]) or 1) * size
        if txt.strip():
            items.append((m[4], m[5], txt, sc, len(txt)))
        adv = len(txt) * size * 0.5
        tm = (tm[0], tm[1], tm[2], tm[3], tm[4] + adv * tm[0], tm[5] + adv * tm[1])

    for t in _TOK.findall(content):
        if t[:1] in b"(<[]/" or re.fullmatch(rb"[-+]?\d*\.?\d+", t) or t in (b"<<", b">>"):
            ops.append(t)
            continue
        op, args = t, ops
        ops = []
        num = [float(a) for a in args if re.fullmatch(rb"[-+]?\d*\.?\d+", a)]
        if op == b"q":
            stack.append(ctm)
        elif op == b"Q":
            ctm = stack.pop() if stack else ctm
        elif op == b"cm" and len(num) >= 6:
            ctm = _mul(tuple(num[-6:]), ctm)
        elif op == b"BT":
            tm = tlm = (1, 0, 0, 1, 0, 0)
        elif op == b"Tf":
            names = [a for a in args if a.startswith(b"/")]
            font = names[-1][1:] if names else font
            size = num[-1] if num else size
        elif op == b"TL" and num:
            lead = num[-1]
        elif op in (b"Td", b"TD") and len(num) >= 2:
            if op == b"TD":
                lead = -num[-1]
            tlm = _mul((1, 0, 0, 1, num[-2], num[-1]), tlm)
            tm = tlm
        elif op == b"Tm" and len(num) >= 6:
            tlm = tm = tuple(num[-6:])
        elif op == b"T*":
            tlm = _mul((1, 0, 0, 1, 0, -lead), tlm)
            tm = tlm
        elif op in (b"Tj", b"'", b'"'):
            if op != b"Tj":
                tlm = _mul((1, 0, 0, 1, 0, -lead), tlm)
                tm = tlm
            for a in args[::-1]:
                if a[:1] in b"(<":
                    show(_literal(a) if a[:1] == b"(" else bytes.fromhex(re.sub(rb"\s", b"", a[1:-1]).decode() + ("0" if len(re.sub(rb"\s", b"", a[1:-1])) % 2 else "")))
                    break
        elif op == b"TJ":
            for a in args:
                if a[:1] == b"(":
                    show(_literal(a))
                elif a[:1] == b"<":
                    h = re.sub(rb"\s", b"", a[1:-1])
                    show(bytes.fromhex((h + (b"0" if len(h) % 2 else b"")).decode()))
                elif re.fullmatch(rb"[-+]?\d*\.?\d+", a):
                    d = -float(a) / 1000 * size
                    tm = (tm[0], tm[1], tm[2], tm[3], tm[4] + d * tm[0], tm[5] + d * tm[1])
                    if float(a) < -250:
                        items.append((None, None, " ", 0, 0))
    return items


def _lines(items) -> list[str]:
    rows = {}
    pend_space = False
    last = None
    for x, y, t, sc, n in items:
        if x is None:
            pend_space = True
            continue
        key = round(y / max(2.0, sc * 0.45))
        rows.setdefault(key, []).append([x, t, sc, n, pend_space and last == key])
        pend_space, last = False, key
    out = []
    for key in sorted(rows, reverse=True):                 # du haut vers le bas de la page
        parts = sorted(rows[key], key=lambda p: p[0])
        s, end = "", None
        for x, t, sc, n, sp in parts:
            if end is not None:
                gap = x - end
                s += "    " if gap > sc * 1.6 else (" " if (gap > sc * 0.12 or sp) and not s.endswith(" ") and not t.startswith(" ") else "")
            s += t
            end = x + n * sc * 0.5
        out.append(s.rstrip())
    return out


def pdf_items(pdf: bytes) -> list[tuple[int, float, float, str]]:
    """Morceaux de texte avec leur position (page, x, y) : pour lire les feuilles en colonnes."""
    out = []
    _pdf_walk(pdf, lambda k, items: out.extend((k, round(x, 1), round(y, 1), t) for x, y, t, _, _ in items if x is not None))
    return out


def pdf_text(pdf: bytes) -> tuple[str, list[str]]:
    lines = []
    links = _pdf_walk(pdf, lambda k, items: lines.extend(_lines(items) + [""]))
    return "\n".join(lines), links


def _pdf_walk(pdf: bytes, sink):
    """(texte ligne par ligne, liens trouvés dans le document)."""
    objs = _objects(pdf)
    links = [m.decode("latin-1") for m in re.findall(rb"/URI\s*\(((?:\\.|[^\\)])*)\)", pdf)]
    for d, _ in objs.values():
        links += [m.decode("latin-1") for m in re.findall(rb"/URI\s*\(((?:\\.|[^\\)])*)\)", d)]
    pages = [n for n, (d, _) in objs.items() if re.search(rb"/Type\s*/Page(?![s\w])", d)]
    order = []
    for n, (d, _) in objs.items():                      # ordre des pages depuis /Kids
        if re.search(rb"/Type\s*/Pages\b", d) and not re.search(rb"/Parent\s", d):
            def walk(k):
                dk = objs.get(k, (b"", None))[0]
                if re.search(rb"/Type\s*/Pages\b", dk):
                    kids = re.search(rb"/Kids\s*\[([^\]]*)\]", dk)
                    for kk in re.findall(rb"(\d+)\s+\d+\s+R", kids.group(1) if kids else b""):
                        walk(int(kk))
                elif k in pages:
                    order.append(k)
            walk(n)
    order = order or sorted(pages)
    cache = {}
    lines = []                                            # pages déjà lues
    for p in order:
        d = objs[p][0]
        res = _dict_at(d, b"Resources", objs)
        if not res:                                       # ressources héritées du parent
            par = _ref(d, b"Parent")
            res = _dict_at(objs.get(par, (b"", None))[0], b"Resources", objs) if par else b""
        fd = _dict_at(res, b"Font", objs)
        fonts = {}
        for name, num in re.findall(rb"/([^\s/<>\[\]()]+)\s+(\d+)\s+\d+\s+R", fd):
            num = int(num)
            if num not in cache:
                fobj = objs.get(num, (b"", None))[0]
                tu = _ref(fobj, b"ToUnicode")
                cache[num] = _cmap(objs[tu][1] or b"") if tu and tu in objs and objs[tu][1] else ({}, 1)
            fonts[name] = cache[num]
        cont = b""
        m = re.search(rb"/Contents\s*\[([^\]]*)\]", d)
        refs = [int(x) for x in re.findall(rb"(\d+)\s+\d+\s+R", m.group(1))] if m else ([_ref(d, b"Contents")] if _ref(d, b"Contents") else [])
        for r in refs:
            cont += (objs.get(r, (b"", None))[1] or b"") + b"\n"
        sink(len(lines), _page_items(cont, fonts))
        lines.append(p)
    return list(dict.fromkeys(links))


def xlsx_rows(data: bytes) -> list[list[str]]:
    """Feuille Excel (.xlsx) la plus remplie, en lignes de cellules texte."""
    import io
    import zipfile
    import xml.etree.ElementTree as ET
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    z = zipfile.ZipFile(io.BytesIO(data))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
    best = []
    for name in sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)):
        rows = []
        for r in ET.fromstring(z.read(name)).iter("{%s}row" % ns["m"]):
            cells = {}
            for c in r.findall("m:c", ns):
                ref = c.get("r") or ""
                col = 0
                for ch in re.match(r"[A-Z]*", ref).group(0):
                    col = col * 26 + ord(ch) - 64
                v = c.find("m:v", ns)
                t = c.get("t")
                if t == "s" and v is not None:
                    val = shared[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter("{%s}t" % ns["m"]))
                else:
                    val = v.text if v is not None else ""
                    if val and re.fullmatch(r"0\.\d+", val) and float(val) < 1:   # heure Excel (fraction de jour)
                        sec = round(float(val) * 86400)
                        val = f"{sec // 3600:02d}:{sec % 3600 // 60:02d}" if sec >= 3600 else f"{sec // 60:02d}:{sec % 60:02d}"
                cells[max(col, 1) - 1] = val or ""
            if cells:
                rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
        if sum(len(r) for r in rows) > sum(len(r) for r in best):
            best = rows
    return best
