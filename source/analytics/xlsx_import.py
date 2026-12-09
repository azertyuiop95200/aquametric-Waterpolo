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
    out = []
    try:
        wb = ET.fromstring(_read(z, "xl/workbook.xml"))
        rels = ET.fromstring(_read(z, "xl/_rels/workbook.xml.rels"))
        targets = {rel.get("Id"): rel.get("Target", "").lstrip("/") for rel in rels.iterfind("rel:Relationship", NS)}
        for sheet in wb.iterfind("m:sheets/m:sheet", NS):
            target = targets.get(sheet.get(f"{{{NS['r']}}}id"))
            if target:
                out.append((sheet.get("name") or f"Feuille {len(out) + 1}",
                            target if target.startswith("xl/") else "xl/" + target))
    except (KeyError, AttributeError, ET.ParseError):
        pass
    return out or [("Feuille 1", "xl/worksheets/sheet1.xml")]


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
    z, shared, time_styles = _open(raw)
    with z:
        try:
            sheet = ET.fromstring(_read(z, _first_sheet_path(z)))
        except (KeyError, ET.ParseError) as exc:
            raise ValueError("aucune feuille lisible dans le fichier Excel") from exc
    return _sheet_to_csv(sheet, shared, time_styles)


def xlsx_sheets(raw: bytes) -> list[tuple[str, str]]:
    """Toutes les feuilles NON vides du classeur : [(nom, texte CSV)] (P1-48).

    Un classeur « une feuille par période » (Q1, Q2…) ou précédé d'une feuille « Infos » perdait avant
    tout sauf la première feuille, sans le dire. ValueError si le fichier est illisible ou sans feuille
    lisible ; une feuille vide est ignorée.
    """
    z, shared, time_styles = _open(raw)
    out, total_rows = [], 0
    with z:
        for name, path in _sheet_paths(z):
            try:
                sheet = ET.fromstring(_read(z, path))
            except (KeyError, ET.ParseError):
                continue
            try:
                text = _sheet_to_csv(sheet, shared, time_styles)
            except ValueError as exc:
                if "vide" in str(exc):
                    continue
                raise
            total_rows += text.count("\n")
            if total_rows > MAX_ROWS:
                raise ValueError(f"trop de lignes dans le fichier Excel (max {MAX_ROWS})")
            out.append((name, text))
    if not out:
        raise ValueError("feuille Excel vide")
    return out


def _sheet_to_csv(sheet, shared, time_styles) -> str:
    table: list[list[tuple[str, bool, bool]]] = []
    overflow: list[bool] = []  # P1-228 : la ligne a une cellule non vide au-delà de MAX_COLS
    for row in sheet.iterfind("m:sheetData/m:row", NS):
        if len(table) >= MAX_ROWS:
            raise ValueError(f"trop de lignes dans la feuille Excel (max {MAX_ROWS})")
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
                text = shared[int(text)] if text.isdigit() and int(text) < len(shared) else ""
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
    if not table:
        raise ValueError("feuille Excel vide")
    hidx = _header_row(table)
    if overflow[hidx]:
        # Avant : les colonnes au-delà de la 40e étaient retirées sans le dire (joueuse, issue… perdues).
        raise ValueError(f"en-têtes au-delà de la colonne {MAX_COLS} : non lus — garder les colonnes utiles "
                         f"parmi les {MAX_COLS} premières (ou exporter en CSV)")
    headers = [h.strip().lower() for h, *_ in table[hidx]]
    from analytics.app_bridge import _header_map
    mapping = _header_map(headers)
    keys = [mapping.get(h, h) for h in headers]  # « Clock », « Time code »… reconnus pour la conversion d'heure
    from analytics.box_score import _column as box_column
    keys = ["minutes" if box_column(h) == "minutes" and k == h else k for k, h in zip(keys, headers)]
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


def _header_row(table) -> int:
    """Ligne d'en-tête : la 1re des 10 premières qui contient les colonnes d'un journal d'événements (ou une
    colonne chrono / video_s) ; 0 sinon."""
    from analytics.app_bridge import REQUIRED_COLUMNS, _header_map
    for i, cells in enumerate(table[:10]):
        names = [h.strip().lower() for h, *_ in cells if h.strip()]
        if set(REQUIRED_COLUMNS) <= set(_header_map(names).values()):
            return i
    return 0
