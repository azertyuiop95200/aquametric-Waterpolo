"""Lecture d'une feuille Excel (.xlsx) d'événements, sans dépendance externe (zipfile + XML).

``xlsx_sheets`` lit toutes les feuilles non vides (``xlsx_to_csv`` : la première seule), converties en CSV au format du codage
(mêmes colonnes, mêmes règles de validation ensuite). Les formules ne sont pas recalculées :
la valeur mise en cache par Excel est utilisée.

Heures Excel : une cellule au format heure contient une fraction de jour.
- colonne ``chrono`` : convertie en « mm:ss ». Une période ne dure que 8 min ; si la valeur
  dépasse la durée d'une période ET tombe sur une minute entière, c'est qu'une saisie « 07:00 »
  (mm:ss) a été lue par Excel comme 7 h 00 : elle est ramenée à 7 min 00. Sinon la valeur est
  laissée telle quelle et la validation du codage la rejettera (rien n'est inventé).
  Cellule AFFICHÉE sans secondes (format « h:mm » / « hh:mm », appliqué d'office par Excel quand on tape « 0:05 ») et
  valeur sans secondes : la saisie « a:b » vue à l'écran est un chrono m:ss — « 0:05 » = 5 s restantes, pas 5 min (P1-111).
- colonne ``video_s`` : convertie en secondes, selon la lecture d'Excel (h:mm:ss).
"""
from __future__ import annotations

import csv
import bisect
import io
import math
import re
import zipfile
import zlib
import xml.etree.ElementTree as ET

from analytics.events import PERIOD_S

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "rel": "http://schemas.openxmlformats.org/package/2006/relationships"}
MAX_UNCOMPRESSED = 20_000_000  # garde-fou contre les archives « bombes »
MAX_ROWS = 5000
MAX_COLS = 100  # P1-228 : 40 avant ; au-delà, une colonne d'en-tête fait refuser la feuille (plus de perte silencieuse)
BUILTIN_TIME_FORMATS = set(range(14, 23)) | {45, 46, 47}


def _read(z: zipfile.ZipFile, path: str) -> bytes:
    """Contenu d'une entrée de l'archive ; KeyError si absente, ValueError si endommagée ou chiffrée (P1-164).

    Avant, une somme de contrôle fausse (fichier tronqué puis « réparé », transfert corrompu), une archive chiffrée
    ou une compression inconnue levait BadZipFile / RuntimeError / NotImplementedError : erreur serveur 500 au lieu du
    message « fichier illisible » dans la liste des fichiers refusés."""
    try:
        return z.read(path)
    except KeyError:
        raise
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError, OSError) as exc:
        raise ValueError("fichier Excel illisible (archive endommagée, chiffrée ou compression non gérée) — "
                         "le rouvrir dans Excel et l'enregistrer à nouveau en .xlsx") from exc


def is_xlsx(raw) -> bool:
    return isinstance(raw, (bytes, bytearray)) and bytes(raw[:4]) == b"PK\x03\x04"


OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def is_xls(raw) -> bool:
    """Conteneur OLE2 : classeur Excel 97-2003 (.xls) — ou .xlsx protégé par mot de passe (P2-420)."""
    return isinstance(raw, (bytes, bytearray)) and bytes(raw[:8]) == OLE_MAGIC


_HTML_START = re.compile(rb"^(?:\xef\xbb\xbf)?\s*<", re.S)
_HTML_TABLE = re.compile(rb"<table\b[^>]*>.*?<tr\b", re.I | re.S)


def is_html_table(raw) -> bool:
    """Page web contenant un tableau : « Exporter vers Excel » de nombreux sites écrit en réalité du HTML nommé
    « .xls » (P2-421). UTF-8 / Windows-1252 seulement (un export UTF-16 n'a pas été rencontré)."""
    if not isinstance(raw, (bytes, bytearray)):
        return False
    head = bytes(raw[:2_000_000])
    return bool(_HTML_START.match(head)) and bool(_HTML_TABLE.search(head))


SSML_NS = "urn:schemas-microsoft-com:office:spreadsheet"


def is_spreadsheetml(raw) -> bool:
    """« Classeur XML 2003 » d'Excel (SpreadsheetML, P2-422) : enregistré en .xml ou renommé .xls par des exports."""
    if not isinstance(raw, (bytes, bytearray)):
        return False
    head = bytes(raw[:4096])
    return bool(_HTML_START.match(head)) and SSML_NS.encode() in head and b"Workbook" in head


def is_workbook(raw) -> bool:
    """Classeur lu feuille par feuille (.xlsx / .xlsm / .ods / .xls / tableau HTML / XML 2003) plutôt qu'en CSV."""
    return is_xlsx(raw) or is_xls(raw) or is_spreadsheetml(raw) or is_html_table(raw)


def _col_index(ref: str, default: int = 0) -> int:
    """Colonne (0 = A) d'une référence « B7 ». Sans référence (attribut ``r`` facultatif dans le format :
    certains générateurs l'omettent), ``default`` = colonne qui suit la cellule précédente (P1-95)."""
    letters = re.match(r"[A-Z]+", (ref or "").upper())
    if not letters:
        return default
    n = 0
    for ch in letters.group(0):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _int_attr(value, default: int = 0) -> int:
    """Attribut entier (« s », « numFmtId ») ; malformé = valeur par défaut (P3-56).

    Avant : « s="x" » ou « 1.5 » (générateur tiers) faisait refuser le classeur entier avec le message Python anglais
    « invalid literal for int() with base 10 ». Un style illisible = pas de format heure : la case est lue telle quelle."""
    try:
        return int(value or default)
    except (TypeError, ValueError):
        return default


HOURS_MINUTES_FORMATS = {18, 20}  # « h:mm AM/PM », « h:mm » : affichés sans secondes


def _time_styles(z: zipfile.ZipFile) -> dict[int, bool]:
    """{indice de style (attribut s) : affiché heures:minutes SANS secondes} pour les formats date/heure."""
    try:
        root = ET.fromstring(_read(z, "xl/styles.xml"))
    except KeyError:
        return {}
    except ET.ParseError as exc:  # P1-164 : styles illisibles = fichier illisible, pas une erreur serveur
        raise ValueError("fichier Excel illisible (styles)") from exc
    custom = {}
    for fmt in root.iterfind("m:numFmts/m:numFmt", NS):
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", fmt.get("formatCode", "").lower())
        if bool(re.search(r"[hms]", code)) and "0.0" not in code:
            custom[_int_attr(fmt.get("numFmtId"), -1)] = "h" in code and "s" not in code and not re.search(r"[dy]", code)
    out = {}
    for i, xf in enumerate(root.iterfind("m:cellXfs/m:xf", NS)):
        fid = _int_attr(xf.get("numFmtId"))
        if fid in custom:
            out[i] = custom[fid]
        elif fid in BUILTIN_TIME_FORMATS:
            out[i] = fid in HOURS_MINUTES_FORMATS
    return out


def _sheet_paths(z: zipfile.ZipFile) -> list[tuple[str, str]]:
    """[(nom de la feuille, chemin XML)] dans l'ordre du classeur ; repli sur sheet1.xml."""
    return [(name, path) for name, path, _ in _sheet_entries(z)]


def _sheet_entries(z: zipfile.ZipFile) -> list[tuple[str, str, bool]]:
    """[(nom, chemin XML, masquée)] : ``state="hidden"`` / ``"veryHidden"`` = feuille masquée (P1-391)."""
    out = []
    try:
        wb = ET.fromstring(_read(z, "xl/workbook.xml"))
        rels = ET.fromstring(_read(z, "xl/_rels/workbook.xml.rels"))
        targets = {rel.get("Id"): rel.get("Target", "").lstrip("/") for rel in rels.iterfind("rel:Relationship", NS)}
        for sheet in wb.iterfind("m:sheets/m:sheet", NS):
            target = targets.get(sheet.get(f"{{{NS['r']}}}id"))
            if target:
                out.append((sheet.get("name") or f"Feuille {len(out) + 1}",
                            target if target.startswith("xl/") else "xl/" + target,
                            (sheet.get("state") or "visible") in ("hidden", "veryHidden")))
    except (KeyError, AttributeError, ET.ParseError):
        pass
    return out or [("Feuille 1", "xl/worksheets/sheet1.xml", False)]


def _first_sheet_path(z: zipfile.ZipFile) -> str:
    return _sheet_paths(z)[0][1]


def _fmt_seconds(secs: float) -> str:
    return f"{secs:.3f}".rstrip("0").rstrip(".")


MAX_TIME_VALUE = 1e6  # P1-288 : au-delà (~2 700 ans), la fraction de jour n'a plus de précision : valeur non lue


def _check_time(value: float) -> None:
    """ValueError si la case « heure » contient une valeur non finie ou démesurée (P1-288).

    Avant : « inf » / 1e400 levait OverflowError (erreur serveur 500) et 1e300 devenait le chrono « 00:00 »
    (fraction de jour perdue) — une valeur inventée. Le texte brut est alors gardé et la validation le rejette."""
    if not math.isfinite(value) or abs(value) >= MAX_TIME_VALUE:
        raise ValueError("valeur d'heure non lisible")


def _time_value(header: str, value: float, hours_minutes: bool = False) -> str:
    _check_time(value)
    secs = round((value % 1) * 86400, 3)
    if header == "chrono":
        if secs % 60 == 0 and ((hours_minutes and secs > 0) or (secs > PERIOD_S and secs / 60 <= PERIOD_S)):
            secs = secs / 60  # « 07:00 » saisi mm:ss, lu par Excel comme 7 h 00
        return f"{int(secs // 60):02d}:{_fmt_seconds(secs % 60).zfill(2)}"
    return _fmt_seconds(secs)


def _playing_time(value: float, hours_minutes: bool = False) -> str:
    """Temps de jeu d'une feuille de totaux saisi « 24:35 » (min:s) dans une case au format heure -> « 24:35 ».

    Avant : la valeur brute (fraction de jour, 1,024 ou 0,017) était lue comme 1 ou 0,02 minute. Excel lit « 24:35 »
    comme 24 h 35 : affichage h:mm sans secondes, ou durée entière en minutes au-delà d'une heure (un temps de jeu
    dépasse rarement 45 min) = heures:minutes saisies pour minutes:secondes. Sinon la durée est lue telle quelle."""
    _check_time(value)
    if value < 0:
        raise ValueError("temps négatif")
    total_s = round(value * 86400)
    if total_s % 60 == 0 and total_s > 0 and (hours_minutes or (total_s > 3600 and total_s <= 60 * 3600)):
        minutes, seconds = total_s // 3600, (total_s % 3600) // 60
    else:
        minutes, seconds = total_s // 60, total_s % 60
    return f"{minutes}:{seconds:02d}"


def _open(raw: bytes):
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except (zipfile.BadZipFile, NotImplementedError, OSError, EOFError) as exc:  # P1-164 : archive exotique
        raise ValueError("fichier Excel illisible") from exc
    if sum(i.file_size for i in z.infolist()) > MAX_UNCOMPRESSED:
        z.close()
        raise ValueError("fichier Excel trop volumineux une fois décompressé")
    try:
        shared = [("".join(t.text or "" for t in si.iterfind(".//m:t", NS)))
                  for si in ET.fromstring(_read(z, "xl/sharedStrings.xml")).iterfind("m:si", NS)]
    except KeyError:
        shared = []
    except ValueError:
        z.close()
        raise
    except ET.ParseError as exc:
        z.close()
        raise ValueError("fichier Excel illisible") from exc
    try:
        styles = _time_styles(z)
    except ValueError:
        z.close()
        raise
    return z, shared, styles


def xlsx_to_csv(raw: bytes) -> str:
    """Convertit la première feuille en texte CSV (séparateur ',') ; ValueError si illisible."""
    if is_ods(raw):
        return ods_sheets(raw)[0][1]
    z, shared, time_styles = _open(raw)
    with z:
        try:
            sheet = ET.fromstring(_read(z, _first_sheet_path(z)))
        except (KeyError, ET.ParseError) as exc:
            raise ValueError("aucune feuille lisible dans le fichier Excel") from exc
    return _sheet_to_csv(sheet, shared, time_styles)


def _hidden_only(hidden: list[str]) -> ValueError:
    names = ", ".join(f"« {n[:40]} »" for n in hidden[:6])
    return ValueError(f"seules des feuilles masquées contiennent des données ({names}) : les afficher dans le "
                      "classeur (clic droit sur un onglet › Afficher) puis réimporter")


def xlsx_sheets(raw: bytes, time_kind=None, hidden=None) -> list[tuple[str, str]]:
    """Toutes les feuilles NON vides du classeur : [(nom, texte CSV)] (P1-48).

    Un classeur « une feuille par période » (Q1, Q2…) ou précédé d'une feuille « Infos » perdait avant
    tout sauf la première feuille, sans le dire. ValueError si le fichier est illisible ou sans feuille
    lisible ; une feuille vide est ignorée. Un classeur LibreOffice (.ods) est lu de la même façon (P2-335).

    P1-391 : les feuilles MASQUÉES (listes déroulantes, feuille « Exemple » d'un modèle) ne sont pas lues — leurs
    lignes d'exemple comptaient comme des buts du match. Les noms des feuilles masquées non vides sont ajoutés à
    ``hidden`` (liste fournie par l'appelant) pour être signalés ; si seules des feuilles masquées ont des données,
    ValueError explicite.
    """
    if is_ods(raw):
        return ods_sheets(raw, time_kind, hidden)
    if is_xls(raw):
        return xls_sheets(raw, time_kind, hidden)
    if is_spreadsheetml(raw):
        return spreadsheetml_sheets(raw, time_kind, hidden)
    if is_html_table(raw):
        return html_sheets(raw, time_kind)
    z, shared, time_styles = _open(raw)
    out, total_rows, masked = [], 0, []
    with z:
        for name, path, is_hidden in _sheet_entries(z):
            try:
                sheet = ET.fromstring(_read(z, path))
            except (KeyError, ET.ParseError):
                continue
            try:
                text = _sheet_to_csv(sheet, shared, time_styles, time_kind)
            except ValueError as exc:
                if "vide" in str(exc):
                    continue
                if is_hidden:  # feuille masquée trop large / trop longue : non lue, signalée
                    masked.append(name)
                    continue
                raise
            if is_hidden:
                if text.replace(",", "").strip():
                    masked.append(name)
                continue
            total_rows += text.count("\n")
            if total_rows > MAX_ROWS:
                raise ValueError(f"trop de lignes dans le fichier Excel (max {MAX_ROWS})")
            out.append((name, text))
    if hidden is not None:
        hidden.extend(masked)
    if not out and masked:
        raise _hidden_only(masked)
    if not out:
        raise ValueError("feuille Excel vide")
    return out


def formulas_without_value(raw):
    """P1-954 : [(onglet, [cases])] des formules dont le classeur n'a PAS enregistré le résultat (fichier créé par un programme, jamais ouvert dans
    un tableur) : la case est lue vide. Avant : buts et tirs perdus sans un mot. .xlsx seulement ; rien n'est calculé à la place du tableur."""
    if not is_xlsx(raw):
        return []
    out = []
    try:
        z, _shared, _styles = _open(raw)
        with z:
            for name, path, is_hidden in _sheet_entries(z):
                if is_hidden:
                    continue
                cells = [c.get('r', '?') for c in ET.fromstring(_read(z, path)).iterfind('m:sheetData/m:row/m:c', NS)
                         if c.find('m:f', NS) is not None and not (c.findtext('m:v', '', NS) or '').strip() and c.get('t') != 'str']
                if cells:
                    out.append((name, cells))
    except (KeyError, ValueError, ET.ParseError, zipfile.BadZipFile):
        return []
    return out


def _sheet_to_csv(sheet, shared, time_styles, time_kind=None) -> str:
    table: list[list[tuple[str, bool, bool]]] = []
    overflow: list[bool] = []  # P1-228 : la ligne a une cellule non vide au-delà de MAX_COLS
    numbers: dict[int, int] = {}  # n° de ligne Excel -> indice dans ``table``
    for row in sheet.iterfind("m:sheetData/m:row", NS):
        if len(table) >= MAX_ROWS:
            raise ValueError(f"trop de lignes dans la feuille Excel (max {MAX_ROWS})")
        numbers[_int_attr(row.get("r"), len(table) + 1)] = len(table)
        values: dict[int, tuple[str, bool, bool]] = {}
        idx = -1
        beyond = False
        for c in row.iterfind("m:c", NS):
            idx = _col_index(c.get("r", ""), idx + 1)
            if idx >= MAX_COLS:
                v = c.find("m:v", NS)
                beyond = beyond or bool((v is not None and (v.text or "").strip()) or c.find(".//m:t", NS) is not None)
                continue
            kind, v = c.get("t", "n"), c.find("m:v", NS)
            text = v.text if v is not None and v.text is not None else ""
            is_time = hours_minutes = False
            if kind == "s":
                text = shared[int(text)] if text.isdecimal() and int(text) < len(shared) else ""
            elif kind == "inlineStr":
                text = "".join(t.text or "" for t in c.iterfind(".//m:t", NS))
            elif kind == "b":
                text = "1" if text == "1" else "0"
            elif kind in ("n", "") and text:
                style = _int_attr(c.get("s"))
                is_time, hours_minutes = style in time_styles, bool(time_styles.get(style))
            values[idx] = (text.strip(), is_time, hours_minutes)
        width = max(values) + 1 if values else 0
        cells = [values.get(i, ("", False, False)) for i in range(width)]
        table.append(cells)
        overflow.append(beyond)
    merges, order = [], sorted(numbers)
    for ref in sheet.iterfind("m:mergeCells/m:mergeCell", NS):
        m = re.fullmatch(r"([A-Z]{1,3})(\d{1,7}):([A-Z]{1,3})(\d{1,7})", ref.get("ref") or "")
        if m and int(m.group(2)) in numbers and int(m.group(4)) > int(m.group(2)):
            last = order[bisect.bisect_right(order, int(m.group(4))) - 1]
            merges.append((numbers[int(m.group(2))], numbers[last], _col_index(m.group(1))))
    return _table_to_csv(table, overflow, time_kind, merges)


# P0-911 : cases FUSIONNÉES verticalement (« Quart 1 » ou « Granville » sur 20 lignes) : la valeur n'est écrite que dans la première.
MAX_MERGES = 2000
_MERGED_COLUMNS = {"periode", "equipe", "chrono", "_ecoule", "video_s", "joueur", "nom"}


def _table_to_csv(table, overflow, time_kind=None, merges=()) -> str:
    """Table [(texte, case heure, affichée h:mm)] -> CSV du codage (commun .xlsx / .ods, P2-335). ``merges`` : fusions verticales
    [(1re ligne, dernière ligne, colonne)] (indices de ``table``) ; la valeur est reprise sur les lignes couvertes, seulement sous
    l'en-tête et pour les colonnes qui désignent l'action ou la joueuse (jamais une statistique, qui serait comptée deux fois)."""
    if not table:
        raise ValueError("feuille Excel vide")
    hidx = _header_row(table, time_kind)
    if overflow[hidx]:
        # Avant : les colonnes au-delà de la 40e étaient retirées sans le dire (joueuse, issue… perdues).
        raise ValueError(f"en-têtes au-delà de la colonne {MAX_COLS} : non lus — garder les colonnes utiles "
                         f"parmi les {MAX_COLS} premières (ou exporter en CSV)")
    headers = [h.strip().lower() for h, *_ in table[hidx]]
    # P0-905 : en-tête non reconnu ou plus court que les données (cases fusionnées) : aucune colonne n'est retirée.
    width = max((i + 1 for cells in table[hidx:] for i, (text, *_) in enumerate(cells) if str(text).strip()), default=0)
    headers += [''] * (width - len(headers))
    from analytics.app_bridge import _canon_header, _header_map
    mapping = _header_map(headers, time_kind)  # P2-357 : colonne « Time » déclarée -> case heure convertie
    keys = [mapping.get(h, h) for h in headers]  # « Clock », « Time code »… reconnus pour la conversion d'heure
    from analytics.box_score import _column as box_column
    # P1-981 : « Temps de jeu » (normalisé « temps_de_jeu » par _header_map, pas une colonne de journal) aussi : avant, la case heure « 24:35 » devenait
    # 0,017 minute sans un mot. Une colonne de temps du journal (chrono, minute du match…) n'est jamais lue comme temps de jeu.
    from analytics.quarter_columns import _when

    def playing_time(h):  # « Temps de jeu », et par quart : « Temps de jeu Q1 », « Q1 Temps de jeu » (P1-976)
        when, rest = _when(h) if h else (None, '')
        return box_column(h) == "minutes" or bool(when and rest and box_column(rest) == "minutes")
    keys = ["minutes" if playing_time(h) and k in (h, _canon_header(h)) else k for k, h in zip(keys, headers)]
    for first, last, col in merges[:MAX_MERGES]:
        if not hidx < first < len(table) or col >= len(headers) or col >= len(table[first]):
            continue
        if not {keys[col], box_column(headers[col])} & _MERGED_COLUMNS:
            continue
        for r in range(first + 1, min(last, len(table) - 1) + 1):
            row = table[r]
            if any(text for text, *_ in row):  # ligne vide : rien n'est créé
                row.extend([("", False, False)] * (col + 1 - len(row)))
                if not row[col][0]:
                    row[col] = table[first][col]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    for cells in table[:hidx]:  # lignes de titre gardées : sautées ensuite, numéros de ligne conservés (P2-49)
        writer.writerow([text for text, *_ in cells])
    writer.writerow(headers)
    for cells in table[hidx + 1:]:
        line = []
        for i, header in enumerate(keys):
            text, is_time, hours_minutes = cells[i] if i < len(cells) else ("", False, False)
            if is_time and header == "minutes":
                try:
                    text = _playing_time(float(text), hours_minutes)
                except ValueError:
                    pass
            elif is_time and header in ("chrono", "_ecoule", "video_s"):
                try:
                    text = _time_value("chrono" if header == "_ecoule" else header, float(text), hours_minutes)
                except ValueError:
                    pass
            elif text and re.fullmatch(r"-?\d+\.0+", text):
                text = text.split(".")[0]  # 4.0 -> 4 (numéros de bonnet, périodes)
            line.append(text)
        writer.writerow(line)
    return out.getvalue()


def _header_row(table, time_kind=None) -> int:
    """Ligne d'en-tête : la 1re des 10 premières qui contient les colonnes d'un journal d'événements (ou une
    colonne chrono / video_s) ; 0 sinon."""
    from analytics.app_bridge import REQUIRED_COLUMNS, _header_map
    for i, cells in enumerate(table[:10]):
        names = [h.strip().lower() for h, *_ in cells if h.strip()]
        found = set(_header_map(names, time_kind).values())
        if '_ecoule' in found:
            found.add('chrono')
        if set(REQUIRED_COLUMNS) <= found:
            return i
    # P0-905 : feuille de TOTAUX, ou journal sans colonne période / équipe (données par le nom du fichier), sous une ligne de titre :
    # avant, la ligne de titre (une seule case) était prise pour l'en-tête et toutes les autres colonnes disparaissaient.
    from analytics.app_bridge import AMBIGUOUS_TIME_HEADERS, _canon_header
    from analytics.box_score import _column, _is_box_header
    for i, cells in enumerate(table[:10]):
        names = [h.strip() for h, *_ in cells]
        filled = [n for n in names if n]
        if len(filled) < 2:
            continue
        found = set(_header_map([n.lower() for n in filled], time_kind).values())
        timed = bool({'chrono', '_ecoule'} & found or {_canon_header(n) for n in filled} & AMBIGUOUS_TIME_HEADERS)
        if _is_box_header({_column(n) for n in filled}) or (timed and ('type' in found or len(filled) >= 3)):
            return i
    return 0


# --- P2-335 : classeurs OpenDocument (.ods, LibreOffice / OpenOffice / Google Sheets « Télécharger en .ods ») ---------

ODS_MIMETYPE = b"application/vnd.oasis.opendocument.spreadsheet"
ODS = {"office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
       "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
       "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0"}


def is_ods(raw) -> bool:
    """Archive OpenDocument tableur : entrée « mimetype » (non compressée, en tête d'archive selon la norme)."""
    if not is_xlsx(raw):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            return z.read("mimetype").strip() == ODS_MIMETYPE
    except Exception:
        return False


def _ods_attr(el, ns: str, name: str, default=None):
    return el.get(f"{{{ODS[ns]}}}{name}", default)


def _ods_repeat(el, name: str) -> int:
    n = _int_attr(_ods_attr(el, "table", name), 1)
    return n if n > 0 else 1


_ODS_DURATION = re.compile(r"^-?P(?:(\d+(?:\.\d+)?)D)?(?:T(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?)?$")


def _ods_duration_days(text: str):
    """« PT00H05M30S » / « P1DT2H » -> fraction de jour (même unité qu'une case heure Excel) ; None si illisible."""
    m = _ODS_DURATION.match((text or "").strip().upper())
    if not m or not any(m.groups()):
        return None
    d, h, mi, sec = (float(g) if g else 0.0 for g in m.groups())
    days = d + (h * 3600 + mi * 60 + sec) / 86400
    return -days if text.strip().startswith("-") else days


def _ods_cell_text(cell) -> str:
    parts = []
    for p in cell.iterfind("text:p", ODS):
        parts.append("".join(p.itertext()))
    return "\n".join(parts)


def _ods_cell(cell) -> tuple[str, bool, bool]:
    """(texte, case heure, affichée h:mm) d'une cellule ODS, comme ``_sheet_to_csv`` pour une case .xlsx."""
    kind = _ods_attr(cell, "office", "value-type", "")
    shown = _ods_cell_text(cell).strip()
    if kind in ("float", "percentage", "currency"):
        value = _ods_attr(cell, "office", "value")
        return ((value or shown).strip(), False, False)
    if kind == "boolean":
        value = (_ods_attr(cell, "office", "boolean-value") or "").lower()
        return ("1" if value == "true" else "0", False, False)
    if kind == "time":
        days = _ods_duration_days(_ods_attr(cell, "office", "time-value", ""))
        if days is None:
            return (shown, False, False)
        # « 06:00 » affiché pour PT00H06M00S = minutes:secondes ; pour PT06H00M00S = heures:minutes (sans secondes).
        hm = re.fullmatch(r"(\d{1,2}):(\d{2})(\s?[AaPp][Mm])?", shown)
        total_min = round(abs(days) * 1440)
        hours_minutes = bool(hm and int(hm.group(1)) == (total_min // 60) % 24 and int(hm.group(2)) == total_min % 60
                             and total_min >= 60)
        return (repr(days), True, hours_minutes)
    if kind == "date":
        return (shown or (_ods_attr(cell, "office", "date-value") or ""), False, False)
    return (shown, False, False)


def _ods_hidden_styles(root) -> set:
    """Styles de table « table:display=false » : feuille masquée dans LibreOffice (P1-391)."""
    out = set()
    style_ns = "urn:oasis:names:tc:opendocument:xmlns:style:1.0"
    for style in root.iter(f"{{{style_ns}}}style"):
        if style.get(f"{{{style_ns}}}family") != "table":
            continue
        for props in style.iter(f"{{{style_ns}}}table-properties"):
            if (props.get(f"{{{ODS['table']}}}display") or "").lower() == "false":
                out.add(style.get(f"{{{style_ns}}}name"))
    return out


def ods_sheets(raw: bytes, time_kind=None, hidden=None) -> list[tuple[str, str]]:
    """Toutes les feuilles NON vides d'un classeur .ods : [(nom, texte CSV)] ; ValueError si illisible ou vide.

    Les lignes / colonnes répétées (``number-rows-repeated`` : LibreOffice écrit souvent une ligne vide répétée
    un million de fois en fin de feuille) ne sont développées que si elles contiennent une valeur."""
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except (zipfile.BadZipFile, NotImplementedError, OSError, EOFError) as exc:
        raise ValueError("fichier .ods illisible") from exc
    with z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNCOMPRESSED:
            raise ValueError("fichier .ods trop volumineux une fois décompressé")
        try:
            root = ET.fromstring(_read(z, "content.xml"))
        except KeyError as exc:
            raise ValueError("fichier .ods illisible (contenu absent)") from exc
        except ET.ParseError as exc:
            raise ValueError("fichier .ods illisible") from exc
    out, total_rows, masked = [], 0, []
    hidden_styles = _ods_hidden_styles(root)
    for n_sheet, sheet in enumerate(root.iterfind(".//office:spreadsheet/table:table", ODS), start=1):
        name = _ods_attr(sheet, "table", "name") or f"Feuille {n_sheet}"
        is_hidden = _ods_attr(sheet, "table", "style-name") in hidden_styles
        table, overflow, merges = [], [], []
        pending_empty = 0  # lignes vides gardées seulement si une ligne non vide suit (numéros de ligne conservés)
        for row in sheet.iter(f"{{{ODS['table']}}}table-row"):
            values: dict[int, tuple[str, bool, bool]] = {}
            col, beyond, spans = 0, False, []
            for cell in row:
                if cell.tag not in (f"{{{ODS['table']}}}table-cell", f"{{{ODS['table']}}}covered-table-cell"):
                    continue
                reps = _ods_repeat(cell, "number-columns-repeated")
                content = _ods_cell(cell)
                if content[0]:
                    for i in range(col, col + min(reps, MAX_COLS + 1)):
                        if i >= MAX_COLS:
                            beyond = True
                            break
                        values[i] = content
                    if _ods_repeat(cell, "number-rows-spanned") > 1:
                        spans.append((_ods_repeat(cell, "number-rows-spanned"), col))
                col += reps
            reps = _ods_repeat(row, "number-rows-repeated")
            if not values and not beyond:
                pending_empty += reps
                continue
            if len(table) + pending_empty + reps > MAX_ROWS:
                raise ValueError(f"trop de lignes dans la feuille .ods (max {MAX_ROWS})")
            for _ in range(pending_empty):
                table.append([])
                overflow.append(False)
            pending_empty = 0
            merges.extend((len(table), len(table) + n - 1, c) for n, c in spans)
            width = max(values) + 1 if values else 0
            cells = [values.get(i, ("", False, False)) for i in range(width)]
            for _ in range(reps):
                table.append(list(cells))
                overflow.append(beyond)
        if not table:
            continue
        text = _table_to_csv(table, overflow, time_kind, merges)
        if is_hidden:
            if text.replace(",", "").strip():
                masked.append(name)
            continue
        total_rows += text.count("\n")
        if total_rows > MAX_ROWS:
            raise ValueError(f"trop de lignes dans le fichier .ods (max {MAX_ROWS})")
        out.append((name, text))
    if hidden is not None:
        hidden.extend(masked)
    if not out and masked:
        raise _hidden_only(masked)
    if not out:
        raise ValueError("feuille .ods vide")
    return out


# --- Excel 97-2003 (.xls, format binaire BIFF) — P2-420 -------------------------------------------------------------
# Avant : refusé (« enregistre-le en .xlsx ou CSV »). Or les feuilles de match des fédérations / logiciels de
# table de marque et les vieux modèles de club sont souvent encore en .xls. Lu avec ``xlrd`` (valeurs mises en
# cache par Excel, formats d'heure, feuilles masquées), puis converti par le même ``_table_to_csv`` que .xlsx / .ods :
# mêmes colonnes, mêmes règles de validation, rien d'inventé.

def _xls_number(value: float) -> str:
    if not math.isfinite(value):
        return ""
    return str(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)


def _xls_time_format(book, xf_index) -> tuple[bool, bool]:
    """(case au format heure, affichée h:mm sans secondes) d'après le format de la cellule."""
    try:
        xf = book.xf_list[xf_index]
        fmt = book.format_map.get(xf.format_key)
    except (IndexError, AttributeError, TypeError):
        return False, False
    if fmt is None:
        return False, False
    if xf.format_key in BUILTIN_TIME_FORMATS:
        return True, xf.format_key in HOURS_MINUTES_FORMATS
    code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", (fmt.format_str or "").lower())
    if re.search(r"[hms]", code) and "0.0" not in code:
        return True, "h" in code and "s" not in code and not re.search(r"[dy]", code)
    return False, False


def xls_sheets(raw: bytes, time_kind=None, hidden=None) -> list[tuple[str, str]]:
    """Toutes les feuilles NON vides d'un classeur .xls : [(nom, texte CSV)] ; ValueError si illisible ou vide."""
    try:
        import xlrd
    except ImportError as exc:  # dépendance absente : même consigne qu'avant P2-420
        raise ValueError("format .xls non lu sur ce serveur — ouvre le fichier dans ton tableur et enregistre-le "
                         "en .xlsx (Excel) ou en CSV") from exc
    if b"E\x00n\x00c\x00r\x00y\x00p\x00t\x00e\x00d\x00P\x00a\x00c\x00k\x00a\x00g\x00e" in bytes(raw[:1_000_000]) \
            or b"EncryptedPackage" in bytes(raw[:1_000_000]):
        raise ValueError("classeur Excel protégé par mot de passe : non lu — l'ouvrir dans Excel, retirer le mot de "
                         "passe (Fichier › Informations › Protéger le classeur) et l'enregistrer à nouveau")
    log = io.StringIO()
    book = None
    for formatting in (True, False):  # formats d'heure si possible ; sinon valeurs seules
        try:
            book = xlrd.open_workbook(file_contents=bytes(raw), formatting_info=formatting, logfile=log,
                                      verbosity=0, on_demand=False)
            break
        except Exception as exc:  # BIFF endommagé, OLE sans classeur (Word, .msg…), structure tronquée
            last = exc
    if book is None:
        if "encrypt" in str(last).lower():
            raise ValueError("classeur Excel protégé par mot de passe : non lu — l'ouvrir dans Excel, retirer le mot "
                             "de passe et l'enregistrer à nouveau") from last
        raise ValueError("fichier Excel .xls illisible (endommagé, ou pas un classeur Excel) — le rouvrir dans Excel "
                         "et l'enregistrer en .xlsx ou en CSV") from last
    out, total_rows, masked = [], 0, []
    try:
        for index in range(book.nsheets):
            sheet = book.sheet_by_index(index)
            name = sheet.name or f"Feuille {index + 1}"
            is_hidden = bool(getattr(sheet, "visibility", 0))
            if sheet.nrows > MAX_ROWS:
                raise ValueError(f"trop de lignes dans la feuille Excel (max {MAX_ROWS})")
            table, overflow = [], []
            for r in range(sheet.nrows):
                values: dict[int, tuple[str, bool, bool]] = {}
                beyond = False
                for c in range(sheet.row_len(r)):
                    cell = sheet.cell(r, c)
                    ctype, value = cell.ctype, cell.value
                    is_time = hours_minutes = False
                    if ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR):
                        continue
                    if ctype == xlrd.XL_CELL_TEXT:
                        text = str(value).strip()
                    elif ctype == xlrd.XL_CELL_BOOLEAN:
                        text = "1" if value else "0"
                    elif ctype in (xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_DATE):
                        text = _xls_number(float(value))
                        if ctype == xlrd.XL_CELL_DATE:
                            is_time = True
                            hours_minutes = _xls_time_format(book, cell.xf_index)[1] if cell.xf_index is not None else False
                        elif cell.xf_index is not None:
                            is_time, hours_minutes = _xls_time_format(book, cell.xf_index)
                    else:
                        continue
                    if not text:
                        continue
                    if c >= MAX_COLS:
                        beyond = True
                        continue
                    values[c] = (text, is_time, hours_minutes)
                width = max(values) + 1 if values else 0
                table.append([values.get(i, ("", False, False)) for i in range(width)])
                overflow.append(beyond)
            while table and not table[-1] and not overflow[-1]:
                table.pop()
                overflow.pop()
            if not table:
                continue
            try:
                text = _table_to_csv(table, overflow, time_kind, [
                    (r0, r1 - 1, c0) for r0, r1, c0, _c1 in getattr(sheet, "merged_cells", ()) if r1 - r0 > 1])
            except ValueError as exc:
                if "vide" in str(exc):
                    continue
                if is_hidden:
                    masked.append(name)
                    continue
                raise
            if is_hidden:
                if text.replace(",", "").strip():
                    masked.append(name)
                continue
            total_rows += text.count("\n")
            if total_rows > MAX_ROWS:
                raise ValueError(f"trop de lignes dans le fichier Excel (max {MAX_ROWS})")
            out.append((name, text))
    finally:
        book.release_resources()
    if hidden is not None:
        hidden.extend(masked)
    if not out and masked:
        raise _hidden_only(masked)
    if not out:
        raise ValueError("feuille Excel vide")
    return out


# --- Tableau HTML enregistré en « .xls » (export web) — P2-421 --------------------------------------------------------

def _html_text(raw: bytes) -> str:
    m = re.search(rb"<meta[^>]+charset\s*=\s*[\"']?([\w-]+)", raw[:4096], re.I)
    if m:
        try:
            return raw.decode(m.group(1).decode("ascii"), errors="strict")
        except (LookupError, UnicodeDecodeError):
            pass
    from analytics.app_bridge import _decode
    return _decode(raw)


def html_sheets(raw: bytes, time_kind=None) -> list[tuple[str, str]]:
    """Chaque tableau NON vide d'une page web : [(nom, texte CSV)], comme les feuilles d'un classeur.

    Fusions de colonnes (colspan) recopiées sur les colonnes couvertes, comme un tableur ouvrant la page ; un
    tableau imbriqué n'est lu qu'une fois (au niveau le plus interne). ValueError si aucun tableau lisible."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(_html_text(bytes(raw)), "html.parser")
    out, total_rows = [], 0
    tables = [t for t in soup.find_all("table") if not t.find("table")]
    for n, tbl in enumerate(tables, start=1):
        caption = tbl.find("caption")
        name = (caption.get_text(" ", strip=True) if caption else "") or f"Tableau {n}"
        table, overflow, merges = [], [], []
        below: dict[int, int] = {}  # P0-911 : colonne -> lignes encore couvertes par un « rowspan » (sinon la ligne se décale)
        for tr in tbl.find_all("tr"):
            if len(table) >= MAX_ROWS:
                raise ValueError(f"trop de lignes dans le tableau (max {MAX_ROWS})")
            values: dict[int, tuple[str, bool, bool]] = {}
            col, beyond = 0, False
            covered, below = below, {c: n - 1 for c, n in below.items() if n > 1}
            for cell in tr.find_all(["td", "th"], recursive=False):
                while col in covered:
                    col += 1
                text = re.sub(r"\s+", " ", cell.get_text(" ", strip=True)).strip()
                try:
                    span = max(1, min(int(cell.get("colspan", 1)), MAX_COLS + 1))
                except (TypeError, ValueError):
                    span = 1
                try:
                    rows = max(1, min(int(cell.get("rowspan", 1)), MAX_ROWS))
                except (TypeError, ValueError):
                    rows = 1
                if rows > 1:
                    below.update({c: rows - 1 for c in range(col, min(col + span, MAX_COLS))})
                    merges.append((len(table), len(table) + rows - 1, col))
                for i in range(col, col + span):
                    if i >= MAX_COLS:
                        beyond = beyond or bool(text)
                        break
                    if text:
                        values[i] = (text, False, False)
                col += span
            width = max(values) + 1 if values else 0
            table.append([values.get(i, ("", False, False)) for i in range(width)])
            overflow.append(beyond)
        while table and not table[-1] and not overflow[-1]:
            table.pop()
            overflow.pop()
        if not any(table):
            continue
        try:
            text = _table_to_csv(table, overflow, time_kind, merges)
        except ValueError as exc:
            if "vide" in str(exc):
                continue
            raise
        total_rows += text.count("\n")
        if total_rows > MAX_ROWS:
            raise ValueError(f"trop de lignes dans le fichier (max {MAX_ROWS})")
        out.append((name[:60], text))
    if not out:
        raise ValueError("aucun tableau lisible dans cette page web")
    return out


# --- « Classeur XML 2003 » (SpreadsheetML) — P2-422 -----------------------------------------------------------------
_SS = "{%s}" % SSML_NS
_XL_EXCEL_EPOCH_ORDINAL = 693594  # date(1899, 12, 30).toordinal() : jour 0 des numéros de série Excel


def _ssml_datetime(text: str):
    """« 1899-12-31T00:07:30.000 » -> fraction de jour Excel (comme une case heure .xlsx) ; None si illisible."""
    import datetime as _dt
    try:
        value = _dt.datetime.fromisoformat(text.strip().rstrip("Z"))
    except ValueError:
        return None
    days = value.toordinal() - _XL_EXCEL_EPOCH_ORDINAL
    return days + (value.hour * 3600 + value.minute * 60 + value.second + value.microsecond / 1e6) / 86400


def spreadsheetml_sheets(raw: bytes, time_kind=None, hidden=None) -> list[tuple[str, str]]:
    """Toutes les feuilles NON vides d'un Classeur XML 2003 : [(nom, texte CSV)] ; ValueError si illisible ou vide."""
    if re.search(rb"<!(?:DOCTYPE|ENTITY)", bytes(raw), re.I):  # comme timeline_xml : pas d'entités (bombe XML)
        raise ValueError("classeur XML refusé (déclarations DOCTYPE / ENTITY non lues)")
    try:
        root = ET.fromstring(bytes(raw))
    except ET.ParseError as exc:
        raise ValueError("classeur XML 2003 illisible — l'ouvrir dans Excel et l'enregistrer en .xlsx ou en CSV") from exc
    styles = {}
    for st in root.iter(f"{_SS}Style"):
        fmt = st.find(f"{_SS}NumberFormat")
        code = (fmt.get(f"{_SS}Format") or "") if fmt is not None else ""
        low = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", code.lower())
        if low in ("short time", "medium time", "long time") or (re.search(r"[hms]", low) and "0.0" not in low):
            hm = low in ("short time",) or ("h" in low and "s" not in low and not re.search(r"[dy]", low))
            styles[st.get(f"{_SS}ID")] = hm
    out, total_rows, masked = [], 0, []
    for n_sheet, ws in enumerate(root.iter(f"{_SS}Worksheet"), start=1):
        name = ws.get(f"{_SS}Name") or f"Feuille {n_sheet}"
        visible = ws.find(".//{urn:schemas-microsoft-com:office:excel}Visible")
        is_hidden = visible is not None and (visible.text or "").strip() in ("SheetHidden", "SheetVeryHidden")
        table, overflow, merges = [], [], []
        for tbl in ws.iter(f"{_SS}Table"):
            r_index = 0
            for row in tbl.iter(f"{_SS}Row"):
                try:
                    r_index = max(r_index + 1, int(row.get(f"{_SS}Index") or 0))
                except ValueError:
                    r_index += 1
                if r_index > MAX_ROWS:
                    raise ValueError(f"trop de lignes dans la feuille Excel (max {MAX_ROWS})")
                while len(table) < r_index - 1:
                    table.append([])
                    overflow.append(False)
                values: dict[int, tuple[str, bool, bool]] = {}
                col, beyond = 0, False
                for cell in row.iter(f"{_SS}Cell"):
                    try:
                        col = max(col + 1, int(cell.get(f"{_SS}Index") or 0))
                    except ValueError:
                        col += 1
                    data = cell.find(f"{_SS}Data")
                    kind = data.get(f"{_SS}Type", "String") if data is not None else ""
                    text = "".join(data.itertext()).strip() if data is not None else ""
                    is_time = hours_minutes = False
                    style = cell.get(f"{_SS}StyleID")
                    if kind == "DateTime":
                        serial = _ssml_datetime(text)
                        if serial is not None:
                            text, is_time, hours_minutes = repr(serial), True, bool(styles.get(style, False))
                    elif kind == "Number" and style in styles:
                        is_time, hours_minutes = True, bool(styles[style])
                    elif kind == "Boolean":
                        text = "1" if text in ("1", "true", "TRUE") else "0"
                    elif kind == "Error":
                        text = ""
                    if text and col - 1 >= MAX_COLS:
                        beyond = True
                    elif text:
                        values[col - 1] = (text, is_time, hours_minutes)
                    if (cell.get(f"{_SS}MergeDown") or "").isdecimal() and text:
                        merges.append((r_index - 1, r_index - 1 + int(cell.get(f"{_SS}MergeDown")), col - 1))
                    try:
                        col += max(0, int(cell.get(f"{_SS}MergeAcross") or 0))
                    except ValueError:
                        pass
                width = max(values) + 1 if values else 0
                table.append([values.get(i, ("", False, False)) for i in range(width)])
                overflow.append(beyond)
        while table and not table[-1] and not overflow[-1]:
            table.pop()
            overflow.pop()
        if not any(table):
            continue
        try:
            text = _table_to_csv(table, overflow, time_kind, merges)
        except ValueError as exc:
            if "vide" in str(exc):
                continue
            if is_hidden:
                masked.append(name)
                continue
            raise
        if is_hidden:
            if text.replace(",", "").strip():
                masked.append(name)
            continue
        total_rows += text.count("\n")
        if total_rows > MAX_ROWS:
            raise ValueError(f"trop de lignes dans le fichier Excel (max {MAX_ROWS})")
        out.append((name, text))
    if hidden is not None:
        hidden.extend(masked)
    if not out and masked:
        raise _hidden_only(masked)
    if not out:
        raise ValueError("feuille Excel vide")
    return out


# P3-2480 : date du match écrite dans une ligne de titre d'un classeur (« Date du match » | 12/10/2024), la case date étant
# stockée en NOMBRE (jours depuis 1900, format date) : ``xlsx_to_csv`` la rendait « 45577 », illisible comme date.
BUILTIN_DATE_FORMATS = {14, 15, 16, 17, 22}
_DATE_LABEL = re.compile(r"^\W*(?:date(?:\s+du\s+match)?|match\s+date|date\s+of\s+(?:the\s+)?match)\W*$", re.I)


def _date_styles(z: zipfile.ZipFile) -> set[int]:
    """Indices de style (attribut s) d'un format de DATE (jour / année), intégré ou personnalisé."""
    try:
        root = ET.fromstring(_read(z, "xl/styles.xml"))
    except (KeyError, ET.ParseError, ValueError):
        return set()
    custom = set()
    for fmt in root.iterfind("m:numFmts/m:numFmt", NS):
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", fmt.get("formatCode", "").lower())
        if re.search(r"[dy]", code):
            custom.add(_int_attr(fmt.get("numFmtId"), -1))
    return {i for i, xf in enumerate(root.iterfind("m:cellXfs/m:xf", NS))
            if _int_attr(xf.get("numFmtId")) in custom | BUILTIN_DATE_FORMATS}


def _serial_date(value: float, date1904: bool):
    import datetime
    if not (1 <= value < 2958466) or math.isnan(value):
        return None
    base = datetime.date(1904, 1, 1) if date1904 else datetime.date(1899, 12, 30)
    return base + datetime.timedelta(days=int(value))


def xlsx_title_date(raw):
    """Date d'une case « Date » / « Date du match » des 10 premières lignes de la 1re feuille, la valeur étant dans la case
    suivante de la même ligne (nombre au format date, ou texte « 12/10/2024 ») ; None sinon. Jamais d'exception."""
    from analytics.rules import parse_match_date
    try:
        z, shared, _styles = _open(bytes(raw))
    except (ValueError, TypeError):
        return None
    with z:
        try:
            sheet = ET.fromstring(_read(z, _first_sheet_path(z)))
            wb = ET.fromstring(_read(z, "xl/workbook.xml"))
        except (KeyError, ET.ParseError, ValueError):
            return None
        pr = wb.find("m:workbookPr", NS)
        date1904 = pr is not None and (pr.get("date1904") or "").lower() in ("1", "true")
        dates = _date_styles(z)
    for row in list(sheet.iterfind("m:sheetData/m:row", NS))[:10]:
        labelled = False
        for c in row.iterfind("m:c", NS):
            kind, v = c.get("t", "n"), c.find("m:v", NS)
            text = v.text if v is not None and v.text is not None else ""
            if kind == "s":
                text = shared[int(text)] if text.isdecimal() and int(text) < len(shared) else ""
            elif kind == "inlineStr":
                text = "".join(t.text or "" for t in c.iterfind(".//m:t", NS))
            text = text.strip()
            if not text:
                continue
            if labelled:
                if kind in ("n", "") and _int_attr(c.get("s")) in dates:
                    try:
                        return _serial_date(float(text), date1904)
                    except ValueError:
                        return None
                return parse_match_date(text) if kind in ("s", "inlineStr", "str") else None
            labelled = kind in ("s", "inlineStr", "str") and bool(_DATE_LABEL.match(text))
    return None
