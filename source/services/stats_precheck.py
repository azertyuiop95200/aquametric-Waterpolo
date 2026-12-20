"""P2-726 : pré-lecture des fichiers de stats AVANT l'envoi du formulaire « Nouvelle analyse ».

Dit seulement QUEL réglage facultatif rendrait un fichier lisible (sens de la colonne « Temps », équipe d'un fichier
sans colonne équipe, domicile / extérieur ou bonnet), jamais SA valeur : le sens d'un temps, l'équipe d'une feuille ou
le côté d'une colonne « Home / Away » restent déclarés par l'utilisateur, jamais devinés.

Méthode empirique (pas de copie des règles d'en-têtes) : le fichier est lu par la même fusion que l'import
(``merge_csv_files``) sans réglage, puis avec chacune des valeurs possibles d'un réglage ; le réglage est signalé
seulement si au moins une valeur fait lire PLUS de lignes valides qu'aucun réglage. Rien n'est enregistré.
"""
from __future__ import annotations

from analytics.app_bridge import MAX_IMPORT_BYTES, merge_csv_files, team_aliases

# réglage du formulaire -> valeurs essayées (toutes : le réglage est signalé, aucune valeur n'est proposée)
_TIME_VALUES = ("chrono", "temps_ecoule", "video_s")
_FILE_TEAM_VALUES = ("A", "B")
_VENUE_VALUES = ("domicile", "exterieur", "blanc", "fonce")

# dans l'ordre du volet de réglages du formulaire
LABELS = {
    "notre_equipe": "notre équipe : domicile / extérieur ou couleur de bonnet",
    "equipe_fichiers": "équipe d'un fichier sans colonne équipe",
    "colonne_temps": "sens de la colonne « Temps » (temps restant, écoulé ou de la vidéo)",
}


def _kept(name, raw, *, name_a="", name_b="", venue="", period_s=None, scoreboard=None, time_column=None,
          file_team=None) -> int:
    try:
        _, rows, _, _ = merge_csv_files([(name, raw)], aliases=team_aliases(name_a, name_b, venue),
                                        period_s=period_s, scoreboard=scoreboard, time_column=time_column,
                                        file_team=file_team)
    except ValueError:
        return 0
    return len(rows)


def precheck_file(name: str, raw, *, name_a: str = "", name_b: str = "", period_s=None, scoreboard=None) -> dict:
    """Lignes lues sans réglage, et réglages qui en feraient lire davantage (``needs``, dans l'ordre du formulaire)."""
    if raw is None or len(raw) > MAX_IMPORT_BYTES:
        return {"name": name, "rows": 0, "needs": [], "unread": True}
    common = {"name_a": name_a, "name_b": name_b, "period_s": period_s, "scoreboard": scoreboard}
    base = _kept(name, raw, **common)
    needs = []
    for setting, values, key in (("notre_equipe", _VENUE_VALUES, "venue"),
                                 ("equipe_fichiers", _FILE_TEAM_VALUES, "file_team"),
                                 ("colonne_temps", _TIME_VALUES, "time_column")):
        if any(_kept(name, raw, **common, **{key: value}) > base for value in values):
            needs.append(setting)
    # Deux réglages nécessaires ENSEMBLE (ex. « Temps » ambigu ET aucune colonne équipe) : aucun seul ne suffit.
    if not needs and base == 0:
        for v_time in _TIME_VALUES:
            if _kept(name, raw, **common, time_column=v_time, file_team="A") > 0:
                needs = ["equipe_fichiers", "colonne_temps"]
                break
    return {"name": name, "rows": base, "needs": needs, "unread": False}


def precheck_files(sources, *, name_a: str = "", name_b: str = "", period_s=None, scoreboard=None) -> dict:
    """``sources`` : [(nom, bytes|None)]. Renvoie le détail par fichier et l'union des réglages à ouvrir.
    ``scoreboard`` : lectures du tableau d'affichage d'un match existant (un temps vidéo y devient période / chrono)."""
    files = [precheck_file(n, raw, name_a=name_a, name_b=name_b, period_s=period_s, scoreboard=scoreboard)
             for n, raw in sources]
    needs = []
    for f in files:
        needs.extend(s for s in f["needs"] if s not in needs)
    order = list(LABELS)
    needs.sort(key=order.index)
    return {"files": files, "needs": needs, "labels": {s: LABELS[s] for s in needs}}
