"""P2-807 : archive .zip de fichiers de stats (dossier compressé reçu par mail, « match.zip » d'un autre outil, dossier
complet exporté par AquaMetric) : ses fichiers sont importés comme s'ils avaient été choisis un par un.

Rien n'est écrit sur le disque et aucun chemin de l'archive n'est utilisé (seul le nom du fichier l'est). Chaque fichier
est lu avec la même limite de taille qu'un import direct (la taille annoncée par l'archive n'est jamais crue). Ce qui
n'est pas un fichier de stats (vidéo, PDF, image, notice) n'est pas lu, et c'est dit."""
import io
import re
import zipfile
import zlib
from pathlib import Path, PurePosixPath

ARCHIVE_EXTENSION = ".zip"
MAX_ENTRIES = 5000
_JUNK_NAMES = {"thumbs.db", "desktop.ini"}
_NOTICE = re.compile(r"(?:readme|lisez[ _-]?moi|lire[ _-]?moi)\b.*\.txt", re.I)
# Dossier complet exporté par AquaMetric (« 07_statistiques/ ») : seules ces trois feuilles sont des données d'ORIGINE ;
# les autres CSV (statistiques_*.csv, effectif…) en sont calculés et feraient double emploi.
_OWN_FOLDER = "07_statistiques"
_OWN_SOURCES = ("evenements_codes.csv", "feuille_totaux.csv", "tableau_equipes_importe.csv")


class ArchiveMember:
    """Fichier d'une archive, utilisable comme un ``UploadFile`` par les routes d'import."""

    def __init__(self, filename: str, data: bytes):
        self.filename = filename
        self._data = data
        self.file = io.BytesIO(data)

    async def read(self, size: int = -1) -> bytes:
        return self.file.read(-1 if size is None else size)

    async def close(self) -> None:
        self.file.close()


def is_archive(filename) -> bool:
    return Path(str(filename or "")).suffix.lower() == ARCHIVE_EXTENSION


def _member_path(info: zipfile.ZipInfo) -> PurePosixPath:
    """Nom lisible : les archives macOS écrivent de l'UTF-8 et celles d'anciens Windows du cp850, sans le signaler."""
    name = info.filename
    if not info.flag_bits & 0x800:
        try:
            raw = name.encode("cp437")
        except UnicodeEncodeError:
            raw = b""
        for encoding in ("utf-8", "cp850") if raw else ():
            try:
                name = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
    return PurePosixPath(name.replace("\\", "/"))


def _listing(archive: zipfile.ZipFile):
    """[(chemin, entrée)] des fichiers, sans les fichiers techniques de macOS / Windows."""
    out = []
    for info in archive.infolist():
        path = _member_path(info)
        if info.is_dir() or not path.name or path.name.startswith((".", "~$")) or "__MACOSX" in path.parts \
                or path.name.lower() in _JUNK_NAMES:
            continue
        out.append((path, info))
    return out


def _own_export(entries):
    """Fichiers d'origine d'un dossier exporté par AquaMetric, ou None si ce n'en est pas un."""
    folder = [(p, i) for p, i in entries if len(p.parts) >= 2 and p.parts[-2] == _OWN_FOLDER]
    if "statistiques_equipes.csv" not in {p.name for p, _ in folder}:
        return None
    return [(p, i) for p, i in folder if p.name in _OWN_SOURCES]


def contains_stats(fileobj, extensions) -> bool:
    """L'archive contient-elle au moins un fichier de stats ? (illisible = non). Position du fichier remise au début."""
    try:
        fileobj.seek(0)
        with zipfile.ZipFile(fileobj) as archive:
            return any(p.suffix.lower() in extensions and not _NOTICE.fullmatch(p.name) for p, _ in _listing(archive))
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError):
        return False
    finally:
        fileobj.seek(0)


def expand(uploads, extensions, max_files: int, max_bytes: int):
    """(fichiers à importer, notes, {archive: [noms lus]}). ``ValueError`` (message affichable) si une archive ne peut
    pas être lue. Un nom présent deux fois (« Q1/stats.csv », « Q2/stats.csv ») prend celui de son dossier."""
    files, notes, contents = [], [], {}
    used = {Path(u.filename or "").name.lower() for u in uploads if not is_archive(u.filename)}
    for upload in uploads:
        if not is_archive(upload.filename):
            files.append(upload)
            continue
        label = Path(upload.filename).name
        try:
            upload.file.seek(0)
            with zipfile.ZipFile(upload.file) as archive:
                if len(archive.infolist()) > MAX_ENTRIES:
                    raise ValueError(f"{label} : archive trop grosse (plus de {MAX_ENTRIES} fichiers) — en extraire les "
                                     "fichiers de stats et les importer directement.")
                if {"[Content_Types].xml", "mimetype"} & set(archive.namelist()):
                    raise ValueError(f"{label} : c'est un classeur Excel / LibreOffice renommé en .zip. Rends-lui son "
                                     "extension (.xlsx ou .ods), puis importe ce fichier.")
                entries = _listing(archive)
                own = _own_export(entries)
                if own is not None:
                    if not own:
                        raise ValueError(f"{label} : dossier exporté par AquaMetric sans action codée ni feuille importée "
                                         "(rien à réimporter).")
                    chosen, skipped = own, []
                    notes.append(f"{label} : dossier exporté par AquaMetric — lu : " + ", ".join(p.name for p, _ in own)
                                 + " (les autres fichiers en sont calculés)")
                else:
                    chosen = [(p, i) for p, i in entries if p.suffix.lower() in extensions and not _NOTICE.fullmatch(p.name)]
                    skipped = [p.name for p, i in entries if (p, i) not in chosen]
                if not chosen:
                    what = f" (contient : {', '.join(skipped[:5])}{'…' if len(skipped) > 5 else ''})" if skipped else " (vide)"
                    raise ValueError(f"{label} : aucun fichier de stats lisible dans cette archive{what}. Attendu : .csv, "
                                     ".xlsx, .xls, .ods, .json ou .xml ; une vidéo ou un PDF se choisit hors de l'archive.")
                if len(files) + len(chosen) > max_files:
                    raise ValueError(f"Trop de fichiers (max {max_files}) : {label} en contient {len(chosen)}.")
                names = [p.name.lower() for p, _ in chosen]
                read = []
                for path, info in chosen:
                    if info.flag_bits & 0x1:
                        raise ValueError(f"{label} : archive protégée par un mot de passe. Extrais ses fichiers, puis "
                                         "importe-les directement.")
                    name = path.name
                    if (names.count(name.lower()) > 1 or name.lower() in used) and len(path.parts) >= 2:
                        name = f"{path.parts[-2]} - {name}"
                    base, n = name, 2
                    while name.lower() in used:
                        name, n = f"{Path(base).stem} ({n}){Path(base).suffix}", n + 1
                    used.add(name.lower())
                    with archive.open(info) as member:
                        files.append(ArchiveMember(name, member.read(max_bytes + 1)))
                    read.append(name)
                contents[label] = read
                if skipped:
                    notes.append(f"{label} : {len(skipped)} fichier{'s' if len(skipped) > 1 else ''} non "
                                 f"lu{'s' if len(skipped) > 1 else ''} (pas des fichiers de stats) : "
                                 + ", ".join(skipped[:6]) + ("…" if len(skipped) > 6 else ""))
        except (zipfile.BadZipFile, zlib.error, EOFError, OSError, NotImplementedError, RuntimeError) as exc:
            raise ValueError(f"{label} : archive .zip illisible (abîmée ou compression non prise en charge). Extrais ses "
                             "fichiers, puis importe-les directement.") from exc
    return files, notes, contents
