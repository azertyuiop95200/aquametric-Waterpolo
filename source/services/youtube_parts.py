"""Plusieurs liens YouTube pour un même match (ex. une vidéo par période) — pur Python.

Rien n'est téléchargé : chaque partie est lue dans le lecteur YouTube officiel. La chronologie du
match est la concaténation des parties ; le décalage d'une partie est la somme des durées des
parties précédentes, durées relevées par le lecteur YouTube (jamais devinées). Tant qu'une durée
précédente est inconnue, le décalage de la partie n'est pas connu et aucun instant global n'est
inventé.
"""
from __future__ import annotations

import json
import re

from services.video import truncated_youtube_link, youtube_links, youtube_listing_page, youtube_video_id

MAX_PARTS = 12
MAX_DURATION_S = 6 * 3600


_LISTING_LABEL = {"playlist": "liste de lecture", "chaîne": "chaîne", "recherche": "recherche",
                  "accueil": "page d'accueil"}


def parse_links(text: str) -> tuple[list[dict], list[str]]:
    """Un lien YouTube par ligne → parties ordonnées ``[{url, video_id, duration_s}]`` et erreurs.

    Lignes vides ignorées ; lien non YouTube ou doublon = erreur (rien n'est enregistré par l'appelant
    s'il y a une erreur, pour ne pas décaler la chronologie en silence).
    """
    parts, errors, seen = [], [], set()
    for number, line in enumerate((text or "").splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        # « Q1 : https://youtu.be/… », « www.youtube.com/watch?v=… » sans https:// : lien extrait et complété (P2-56).
        found = youtube_links(line)
        labels = _line_labels(line, len(found))
        for position, url in enumerate(found or [line]):
            label = labels[position] if position < len(labels) else ""
            video_id = youtube_video_id(url)
            if not video_id and truncated_youtube_link(url):
                errors.append(f"ligne {number} : « {url[:60]} » semble tronqué (un identifiant de vidéo YouTube fait "
                              "11 caractères) : recopiez le lien complet depuis le bouton « Partager » de YouTube")
                continue
            if not video_id and youtube_listing_page(url):  # sonde 597 : liste de lecture / chaîne, pas une vidéo
                errors.append(f"ligne {number} : « {url[:60]} » mène à une {_LISTING_LABEL[youtube_listing_page(url)]} "
                              "YouTube, pas à une vidéo : collez le lien de chaque vidéo du match (bouton « Partager »)")
                continue
            if not video_id:
                errors.append(f"ligne {number} : « {url[:60]} » n'est pas un lien de vidéo YouTube")
                continue
            if video_id in seen:
                errors.append(f"ligne {number} : vidéo {video_id} déjà listée")
                continue
            seen.add(video_id)
            part = {"url": url[:500], "video_id": video_id, "duration_s": None}
            if label:
                part["label"] = label  # P2-1397 : « Q2 : https://… » → libellé « Q2 » (journal « Q2.csv » de cette partie)
            parts.append(part)
    if len(parts) > MAX_PARTS:
        errors.append(f"trop de liens ({len(parts)}, max {MAX_PARTS})")
    if not parts and not errors:
        errors.append("aucun lien YouTube fourni")
    return parts, errors


_LINK_START = re.compile(r"(?:https?://)?(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be|youtube-nocookie\.com)/", re.I)


def _line_labels(line: str, count: int) -> list[str]:
    """P2-1397 : texte écrit DEVANT chaque lien d'une ligne (« Q2 : https://… », « Q1 lien ; Q2 lien », « Partie 2 - … ») —
    séparateurs retirés ; vide s'il n'y en a pas, s'il est trop long (> 40 caractères) ou sans lettre ni chiffre. Rien
    si les débuts de liens repérés ne correspondent pas aux liens lus (liens enveloppés, collés…). Jamais deviné :
    seulement ce que l'utilisatrice a écrit, utilisé pour reconnaître un journal de stats nommé comme cette partie."""
    starts = [m.start() for m in _LINK_START.finditer(line or "")]
    if not count or len(starts) != count:
        return []
    labels, previous_end = [], 0
    for k, start in enumerate(starts):
        if k:
            gap = re.search(r"\s", line[starts[k - 1]:start])
            previous_end = starts[k - 1] + gap.start() if gap else start
        label = re.sub(r"^[\s;|,…]+|[\s:;,\-–—=>.|]+$", "", line[previous_end:start]).strip()
        labels.append(label if label and len(label) <= 40 and re.search(r"\w", label) and "://" not in label else "")
    return labels


def keep_known_durations(new_parts: list[dict], old_parts: list[dict]) -> list[dict]:
    """Conserve les durées déjà relevées pour les vidéos qui restent dans la liste."""
    known = {p.get("video_id"): p.get("duration_s") for p in old_parts or []}
    return [dict(p, duration_s=known.get(p["video_id"]) or p.get("duration_s")) for p in new_parts]


def valid_duration(value) -> float | None:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    if not (1 <= seconds <= MAX_DURATION_S):
        return None
    return round(seconds, 3)


def offsets(parts: list[dict]) -> list[float]:
    """Décalages connus (s) : préfixe des parties dont toutes les précédentes ont une durée relevée."""
    result, total = [], 0.0
    for index, part in enumerate(parts or []):
        result.append(round(total, 3))
        duration = valid_duration(part.get("duration_s"))
        if duration is None:
            break  # les parties suivantes ont un décalage inconnu
        total += duration
    return result


def locate(parts: list[dict], global_s: float) -> tuple[int, float] | None:
    """Instant global → (index de partie, instant dans la partie) ; None si hors des parties calées."""
    known = offsets(parts)
    if not known or global_s is None or global_s < 0:
        return None
    for index in range(len(known) - 1, -1, -1):
        if global_s >= known[index]:
            duration = valid_duration(parts[index].get("duration_s"))
            local = global_s - known[index]
            if duration is not None and local > duration + 0.5:
                return None
            return index, round(local, 3)
    return None


def remap(old_parts: list[dict], new_parts: list[dict], global_s: float) -> tuple[float, bool]:
    """Instant de l'ancienne chronologie -> instant de la nouvelle, quand la liste des parties change.

    L'action reste dans la MÊME vidéo au même instant local ; seul le décalage de sa partie change
    (partie ajoutée avant, retirée, réordonnée). Renvoie (instant, ok) :
    - instant non calé dans l'ancienne liste (décalage inconnu) : inchangé, ok (rien à recaler) ;
    - vidéo toujours présente et décalage connu dans la nouvelle liste : nouvel instant, ok ;
    - vidéo retirée ou nouveau décalage inconnu : inchangé, ``ok=False`` (l'appelant ne doit pas le
      garder en silence : il pointerait sur une autre action).
    """
    found = locate(old_parts, global_s)
    if found is None:
        return global_s, True
    index, local = found
    video_id = old_parts[index].get("video_id")
    known = offsets(new_parts)
    for number, part in enumerate(new_parts or []):
        if part.get("video_id") == video_id:
            if number < len(known):
                return round(known[number] + local, 3), True
            return global_s, False
    return global_s, False


def remap_capture(old_parts: list[dict], new_parts: list[dict], part: int) -> tuple[int, float | None]:
    """P1-125 : capture d'onglet de la partie ``part`` (numéro dans l'ancienne liste) -> nouvelle liste.

    Renvoie (nouveau numéro, nouveau décalage). Numéro 0 = vidéo retirée de la liste (ou partie inconnue de
    l'ancienne liste) : la capture est détachée, elle ne doit plus compter dans le rapport du match.
    Décalage None = la vidéo est toujours là mais son début n'est pas calé (durée d'une vidéo précédente
    jamais relevée) : il sera recalculé quand ce sera possible, jamais deviné.
    """
    index = int(part or 0) - 1
    if index < 0 or index >= len(old_parts or []):
        return 0, None
    video_id = old_parts[index].get("video_id")
    known = offsets(new_parts)
    for number, item in enumerate(new_parts or []):
        if item.get("video_id") == video_id:
            return number + 1, (known[number] if number < len(known) else None)
    return 0, None


def capture_offset(parts: list[dict], part: int, stored) -> float | None:
    """Décalage à appliquer à une capture de partie : celui enregistré s'il est connu (>= 0), sinon celui de
    la liste actuelle s'il est calé ; None si la capture est détachée (partie 0) ou pas encore placée."""
    if int(part or 0) <= 0:
        return None
    try:
        value = float(stored)
    except (TypeError, ValueError):
        value = -1.0
    if value >= 0:
        return value
    known = offsets(parts)
    index = int(part) - 1
    return known[index] if index < len(known) else None


def remap_video_seconds(csv_text: str, old_parts: list[dict], new_parts: list[dict],
                        drop_lost: bool = False) -> tuple[str, int, int]:
    """Recale la colonne ``video_s`` d'un codage CSV sur la nouvelle liste de parties.

    Renvoie (CSV, lignes recalées, lignes perdues). Ligne perdue (vidéo retirée / décalage inconnu) :
    instant vidé si ``drop_lost`` (l'événement reste, sans instant vidéo), sinon inchangé.
    """
    import csv
    import io
    if not csv_text:
        return csv_text, 0, 0
    reader = csv.DictReader(io.StringIO(csv_text))
    fields = reader.fieldnames or []
    if "video_s" not in fields:
        return csv_text, 0, 0
    rows, moved, lost = list(reader), 0, 0
    for row in rows:
        raw = str(row.get("video_s") or "").strip().replace(",", ".")
        try:
            value = float(raw)
        except ValueError:
            continue
        new_value, ok = remap(old_parts, new_parts, value)
        if not ok:
            lost += 1
            if drop_lost:
                row["video_s"] = ""
        elif abs(new_value - value) > 1e-6:
            row["video_s"] = f"{new_value:g}"
            moved += 1
    if not moved and not (lost and drop_lost):
        return csv_text, 0, lost
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue(), moved, lost


def part_window(parts: list[dict], start_s: float, end_s: float) -> tuple[str, float, float] | None:
    """Fenêtre [start_s, end_s] de la chronologie du match -> (lien de la partie, début local, fin locale).

    None si l'instant de début n'est dans aucune partie calée (décalage inconnu) : mieux vaut aucun lien
    qu'un lien vers le mauvais moment. La fin est bornée à la durée relevée de la partie.
    """
    try:
        start = float(start_s)
        end = float(end_s)
    except (TypeError, ValueError):
        return None
    found = locate(parts, start)
    if found is None:
        return None
    index, local = found
    part = parts[index]
    url = str(part.get("url") or "")
    if not url.lower().startswith(("http://", "https://")):
        url = f"https://www.youtube.com/watch?v={part.get('video_id')}"
    local_end = local + max(0.5, end - start)
    duration = valid_duration(part.get("duration_s"))
    if duration is not None:
        local_end = min(local_end, duration)
    return url, local, round(max(local_end, local + 0.5), 3)


def dumps(parts: list[dict]) -> str:
    return json.dumps(parts, ensure_ascii=False)


def loads(text: str) -> list[dict]:
    try:
        data = json.loads(text or "[]")
    except (TypeError, ValueError):
        return []
    parts = []
    for item in data if isinstance(data, list) else []:
        if isinstance(item, dict) and item.get("video_id"):
            part = {"url": str(item.get("url") or ""), "video_id": str(item["video_id"]),
                    "duration_s": valid_duration(item.get("duration_s"))}
            label = str(item.get("label") or "").strip()[:40]
            if label:
                part["label"] = label  # P2-1397
            parts.append(part)
    return parts


def shift_candidates(candidates: list[dict], offset_s: float, limit: int = 12) -> list[dict]:
    """Candidats d'une capture de partie (instants dans SA vidéo) -> instants dans la chronologie du match.

    Les candidats restent des candidats à vérifier : seul l'instant est recalé, rien n'est confirmé.
    """
    rows = []
    for c in candidates or []:
        try:
            local = float(c.get("second"))
        except (TypeError, ValueError):
            continue
        if local < 0:
            continue
        rows.append(dict(c, local_s=round(local, 3), global_s=round(float(offset_s or 0) + local, 3)))
    rows.sort(key=lambda r: r["global_s"])
    return rows[:limit]


# --- P2-18 (b2) : rapport automatique agrégé sur toutes les parties capturées -------------------------

_TIME_KEYS = {
    "second", "start", "end", "start_second", "end_second",
    "bracket_start_second", "bracket_end_second", "visual_focus_second", "previous_focus_second",
}


def _shift(value, offset: float, part: int):
    """Instants d'une partie (dans SA vidéo) -> chronologie du match ; chaque dict est étiqueté ``partie``."""
    if isinstance(value, list):
        return [_shift(item, offset, part) for item in value]
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if key in _TIME_KEYS and isinstance(item, (int, float)) and not isinstance(item, bool):
                out[key] = round(float(item) + offset, 3)
            else:
                out[key] = _shift(item, offset, part)
        out.setdefault("partie", part)
        _shift_summary_window(value, out, offset)
        return out
    return value


def _shift_summary_window(raw: dict, out: dict, offset: float) -> None:
    """P3-2714 (sonde 711 `sonde_youtube_capture.py --parties 2 --xml …`) : candidat d'une partie recalé sur la chronologie du
    match (« Partie YouTube 2 (instant dans la chronologie du match) », ▶ 02:11) dont le résumé gardait la fenêtre du bandeau
    dans la vidéo de la partie (« Bandeau confirmé 1-0 → 1-1 entre 38,5 s et 41,7 s ») : fenêtre réécrite avec les mêmes
    instants recalés que ``evidence.bracket_start/end_second`` (128,4 s et 131,6 s). Seulement si le texte contient exactement
    la fenêtre d'origine ; sinon rien n'est touché."""
    try:
        summary, ev = out.get("summary"), raw.get("evidence") or {}
        if not isinstance(summary, str) or not offset:
            return
        a, b = float(ev["bracket_start_second"]), float(ev["bracket_end_second"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return
    sec = lambda v: f"{float(v):.1f}".replace(".", ",") + " s"  # noqa: E731 : même format que autonomous_engine._sec
    old = f"entre {sec(a)} et {sec(b)}"
    if old in summary:
        out["summary"] = summary.replace(old, f"entre {sec(a + offset)} et {sec(b + offset)}", 1)


def _label(items, part: int) -> list:
    rows = []
    for item in items or []:
        if isinstance(item, str):
            rows.append(f"Partie {part} : {item}")
        elif isinstance(item, dict):
            rows.append(dict(item, partie=part))
        else:
            rows.append(item)
    return rows


JUMP_TXT = " de vidéo plus tard (saut de la vidéo) :"


def _link_switch_txt(parts) -> str:
    return f" plus tard dans la chronologie du match (passage de la vidéo {parts[0]} à la vidéo {parts[1]}) :"


def junction_candidates(before: list[dict], after: list[dict], start_after: float, parts: tuple[int, int],
                        known: list[dict], period_s: int | None = None) -> list[dict]:
    """P1-865 : buts et changements de période vus DE PART ET D'AUTRE de la jonction de deux vidéos qui se suivent.

    Chaque partie est analysée seule : une vidéo finie à 3–2 et la suivante commencée à 4–2 ne donnaient aucun candidat,
    le but disparaissait sans trace (une vidéo par période : tous les changements de période et les buts à la sirène).
    Mêmes règles que pour une vidéo unique (``infer_candidates``), instants déjà recalés sur le match ; seuls les
    candidats à cheval sur la jonction sont gardés, et jamais un but déjà proposé dans une partie (``known``)."""
    if not before or not after:
        return []
    from services.autonomous_engine import infer_candidates

    def key(event_type, evidence):
        if event_type == "period_change_candidate":
            return "period", str(evidence.get("before_period")), str(evidence.get("after_period"))
        return str(event_type).rsplit("_", 1)[-1], str(evidence.get("before")), str(evidence.get("after"))

    seen = {key(c.get("event_type"), c.get("evidence") or {}) for c in known}
    out = []
    # P3-2774 : durée de période RÉGLÉE (comme une capture seule, P2-1528) : début de période absent chiffré
    for cand in infer_candidates(list(before) + list(after), [], period_s=period_s):
        ev = cand.evidence
        start, end = ev.get("bracket_start_second"), ev.get("bracket_end_second")
        if start is None or end is None or not float(start) < start_after:
            continue
        # Fin de fenêtre dans la 1re vidéo : seulement l'écran de pause qui montrait déjà le nouveau score.
        if float(end) < start_after and ev.get("bracket_end_source", "live_scoreboard") == "live_scoreboard":
            continue
        if key(cand.event_type, ev) in seen:
            continue
        out.append({
            "id": None, "second": round(float(cand.second), 3), "event_type": cand.event_type,
            "confidence": float(cand.confidence), "confidence_label": cand.confidence_label,
            # P2-2530 : « 0,1 s de vidéo plus tard (saut de la vidéo) » : il n'y a pas de saut dans une vidéo, c'est le
            # passage d'un lien du match au suivant (instants recalés sur la chronologie du match).
            "summary": f"{cand.summary.replace(JUMP_TXT, _link_switch_txt(parts))} Vu entre la fin de la vidéo "
                       f"{parts[0]} et le début de la vidéo {parts[1]}.",
            "evidence": dict(ev, across_parts=list(parts)), "source": "youtube-parts-junction",
            "partie": parts[1] if float(cand.second) >= start_after else parts[0],
        })
    return out


def _drop_spikes_across_parts(observations: list[dict], candidates: list[dict]) -> list[dict]:
    """P1-990 : lecture isolée plus haute vue près de la fin d'une vidéo : le démenti (lectures suivantes) tombe dans la
    vidéo suivante, que chaque analyse de partie ne voit pas. Même règle que pour une vidéo unique
    (``autonomous_engine.disproved_spike_pairs``) sur la chronologie du match reconstituée."""
    from services.autonomous_engine import apply_spike_pairs, disproved_spike_pairs

    rows = []
    for r in observations:
        try:
            int(r["home_score"]), int(r["away_score"]), float(r.get("second", 0) or 0)
        except (KeyError, TypeError, ValueError):
            continue
        rows.append(r)
    items = [(str(c.get("event_type") or ""), c.get("evidence") or {}, float(c.get("second", 0) or 0)) for c in candidates
             if isinstance(c, dict)]
    if len(items) != len(candidates):
        return candidates

    def put(cands, n, evidence, summary):
        cands[n] = dict(cands[n], evidence=evidence, summary=summary)

    return apply_spike_pairs(list(candidates), disproved_spike_pairs(rows, items),
                             get=lambda c: (c.get("evidence") or {}, str(c.get("summary") or "")), put=put)


def _drop_disproved_goals_across_parts(observations: list[dict], candidates: list[dict]) -> list[dict]:
    """P1-1011 : score trop haut relu QUELQUES fois de suite près de la fin d'une vidéo (« 1-2 » lu « 2-2 » sur 3 images),
    puis démenti : dans une vidéo unique, la règle P0-867 (``_drop_disproved_highs`` : démenti 4 fois, deux fois plus
    souvent, pendant 60 s) l'écarte ; mais la fin de la vidéo coupait le démenti, la partie comptait un but, et la
    partie suivante comptait le VRAI but : le même « 1-2 → 2-2 » compté deux fois (5 matchs sur 100 en plusieurs vidéos).
    Même règle sur la chronologie du match reconstituée ; le but est retiré SEULEMENT si le même changement de score est
    proposé plus tard (sinon rien ne change), et la trace est gardée dans celui-ci."""
    from services.autonomous_engine import _drop_disproved_highs, _drop_scattered_highs, _sec, _valid_score_rows

    rows = _valid_score_rows([r for r in observations if isinstance(r, dict)])
    kept = {id(r) for r in _drop_scattered_highs(_drop_disproved_highs(rows))}
    dropped = {round(float(r.get("second", 0) or 0), 3) for r in rows if id(r) not in kept}
    if not dropped:
        return candidates
    out, gone = list(candidates), set()
    for i, cand in enumerate(out):
        ev = (cand.get("evidence") or {}) if isinstance(cand, dict) else {}
        if (not str(cand.get("event_type") or "").startswith("goal_candidate_") or ev.get("across_parts")
                or ev.get("bracket_end_second") is None):
            continue
        side, before, after = ev.get("side"), ev.get("before") or (), ev.get("after") or ()
        if side not in ("home", "away") or len(before) != 2 or len(after) != 2:
            continue
        k = 0 if side == "home" else 1
        end = round(float(ev["bracket_end_second"]), 3)
        if end not in dropped or after[1 - k] != before[1 - k]:
            continue
        for j in range(i + 1, len(out)):
            ev2 = (out[j].get("evidence") or {}) if isinstance(out[j], dict) else {}
            b2, a2 = ev2.get("before") or (), ev2.get("after") or ()
            if (j in gone or not str(out[j].get("event_type") or "").startswith(("goal_candidate_", "score_change_window_"))
                    or ev2.get("side") != side or len(b2) != 2 or len(a2) != 2 or (b2[k], a2[k]) != (before[k], after[k])):
                continue
            start = float(ev2.get("bracket_start_second") or out[j].get("second") or 0)
            low = sum(1 for r in rows if end < float(r.get("second", 0) or 0) <= start
                      and int(r["home_score" if k == 0 else "away_score"]) == int(before[k]))
            out[j] = dict(out[j], evidence=dict(ev2, earlier_disproved_reading={"second": end, "disproved_by": low}),
                          summary=str(out[j].get("summary") or "") + (
                              f" Le même score lu plus tôt, à {_sec(end)} (fin de la vidéo {cand.get('partie')}), démenti "
                              f"ensuite {low} fois par le tableau, a été écarté : un seul but."))
            gone.add(i)
            break
    return [c for n, c in enumerate(out) if n not in gone]


def _drop_overlap_duplicates(candidates: list[dict]) -> tuple[list[dict], list[str]]:
    """P1-1013 : deux vidéos qui se RECOUVRENT (la partie 2 reprend 40 s avant la fin de la partie 1) : le but vu à la fin de
    la 1 était revu au début de la 2 et compté deux fois. Un score ne redescend jamais : le même passage « 1-0 → 1-1 » ne peut
    arriver qu'une fois dans un match. Le candidat d'une vidéo plus tardive est retiré, la trace est gardée dans le premier,
    et une limite dit que les instants de la vidéo suivante sont décalés (son début est compté après la fin de la précédente)."""
    first: dict[tuple, int] = {}
    out, gone, notes = list(candidates), set(), []
    for i, cand in enumerate(out):
        ev = (cand.get("evidence") or {}) if isinstance(cand, dict) else {}
        if not str(cand.get("event_type") or "").startswith(("goal_candidate_", "score_change_window_")):
            continue
        before, after = ev.get("before") or (), ev.get("after") or ()
        if len(before) != 2 or len(after) != 2 or ev.get("side") not in ("home", "away"):
            continue
        try:
            key = (int(before[0]), int(before[1]), int(after[0]), int(after[1]))
        except (TypeError, ValueError):
            continue
        if key not in first:
            first[key] = i
            continue
        j = first[key]
        part_a, part_b = out[j].get("partie"), cand.get("partie")
        if part_a is None or part_b is None or part_a == part_b:
            continue
        if not str(out[j].get("event_type") or "").startswith("goal_candidate_") and str(cand.get("event_type") or "").startswith("goal_candidate_"):
            continue  # fenêtre d'abord, but confirmé ensuite : laissé aux règles P1-990 / P2-992
        evj = out[j].get("evidence") or {}
        out[j] = dict(out[j], evidence=dict(evj, seen_again_in_part=part_b),
                      summary=str(out[j].get("summary") or "") + (
                          f" Le même changement de score ({before[0]}-{before[1]} → {after[0]}-{after[1]}) est revu dans la "
                          f"vidéo {part_b} : vidéos qui se recouvrent, compté une seule fois."))
        gone.add(i)
        note = (f"Les vidéos {part_a} et {part_b} se recouvrent probablement (le même but y est vu deux fois) : compté une "
                f"seule fois ; les instants de la vidéo {part_b} sont décalés d'autant (son début est placé après la fin de la "
                f"vidéo {part_a}).")
        if note not in notes:
            notes.append(note)
    return [c for n, c in enumerate(out) if n not in gone], notes


OVERLAP_MIN_PAIRS = 3
OVERLAP_SPREAD_S = 3.0


def measured_overlap(before: list[dict], after: list[dict]) -> float | None:
    """P1-1043 (reste de P1-1013) : durée du recouvrement de deux vidéos qui se suivent, mesurée par le CHRONO lu du tableau.

    ``before`` / ``after`` : lectures des deux parties, instants déjà recalés sur le match. Un même instant de jeu (même période,
    même chrono) lu à la fin de la 1re et au début de la 2e montre de combien la 2e reprend en arrière. Seules les valeurs
    lues UNE fois de chaque côté comptent (un chrono arrêté se lit plusieurs fois : jamais pris) ; il faut au moins
    ``OVERLAP_MIN_PAIRS`` écarts concordants (± ``OVERLAP_SPREAD_S`` s) et des chronos différents. Sinon None (rien affirmé)."""
    def keyed(rows):
        seen: dict[tuple, list[float]] = {}
        for r in rows or []:
            if not isinstance(r, dict):
                continue
            per, clk, t = r.get("period"), r.get("clock_seconds"), r.get("second")
            if per in (None, "") or clk is None or t is None:
                continue
            try:
                k = (str(per), int(round(float(clk))))
                seen.setdefault(k, []).append(float(t))
            except (TypeError, ValueError):
                continue
        return {k: v[0] for k, v in seen.items() if len(v) == 1}
    a, b = keyed(before), keyed(after)
    # Lectures toutes les quelques secondes : rarement le même chrono des deux côtés. Le chrono le plus proche (± 3 s, même
    # période) sert, corrigé de l'écart de chrono (chrono qui tourne : 1 s de jeu par seconde).
    gaps = []
    for (per, clk), tb in b.items():
        near = [(abs(c - clk), c, ta) for (p2, c), ta in a.items() if p2 == per and abs(c - clk) <= 3]
        if near:
            _, c, ta = min(near)
            gaps.append(tb - (ta + (c - clk)))
    gaps.sort()
    if len(gaps) < OVERLAP_MIN_PAIRS:
        return None
    mid = gaps[len(gaps) // 2]
    close = [g for g in gaps if abs(g - mid) <= OVERLAP_SPREAD_S]
    if len(close) < OVERLAP_MIN_PAIRS or len(close) < 0.8 * len(gaps) or mid < 2:
        return None
    return round(sum(close) / len(close), 1)


def mark_short_parts_refilmed(short: list[dict] | None, windows: list[dict] | None) -> list[dict]:
    """P1-2260 (lacune 665, `--lien-doublon --recapture courte-apres --recapture-partie 1`) : partie p du lien capturée
    seulement en partie (0:28 sur 1:30) alors que la vidéo p+1 reprend avant la fin de la vidéo p (recouvrement mesuré,
    fenêtre ``previous_captured_s`` de P1-2250) : la suite non capturée de la partie p est (au moins en partie) remontrée
    au début de la vidéo p+1, où ses lectures sont nouvelles et gardées. Avant : « de 0:28 à 1:30 … pas encore mesuré …
    aucune action de ce passage n'est vue ; recapturer la partie 1 », faux pour le jeu. Ajoute à l'élément :
    ``refilmed_in_next`` (passage entièrement remontré : partie suivante, instants de la chronologie où il est lu) ou
    ``next_resumes_s`` (la vidéo p+1 ne reprend qu'après : seul le passage jusqu'à cet instant reste non capturé).
    Rien n'est déplacé ni compté ; sans fenêtre mesurée, l'élément est inchangé."""
    items = [dict(x) for x in short or [] if isinstance(x, dict)]
    ends = {}
    for x in items:
        try:
            ends[int(x["part"])] = float(x["offset_s"]) + float(x["captured_s"])
        except (KeyError, TypeError, ValueError):
            continue
    for x in items:
        try:
            part, stop = int(x["part"]), float(x["offset_s"]) + float(x["captured_s"])
        except (KeyError, TypeError, ValueError):
            continue
        win = next((w for w in windows or [] if isinstance(w, dict) and w.get("kind") == "youtube"
                    and list(w.get("parts") or []) == [part, part + 1] and w.get("previous_captured_s") is not None), None)
        if win is None:
            continue
        try:
            lap, junction = float(win["seconds"]), float(win["junction_second"])
        except (KeyError, TypeError, ValueError):
            continue
        resumes = junction - lap  # instant de la vidéo p (chronologie du match) où reprend la vidéo p+1
        seen_from, seen_to = junction + max(0.0, stop - resumes), junction + lap
        nxt = ends.get(part + 1)
        if nxt is not None and nxt < seen_to - 3:
            continue  # vidéo p+1 elle-même capturée trop court pour remontrer ce passage : inchangé
        if resumes <= stop + 3:
            x["refilmed_in_next"] = {"part": part + 1, "from_s": round(seen_from, 1), "to_s": round(seen_to, 1),
                                     "from_start": bool(win.get("from_start"))}
        else:
            x["next_resumes_s"] = round(resumes, 1)
    return items


def aggregate_captures(captures: list[dict], total_parts: int, period_s: int | None = None) -> dict:
    """Agrège les dernières analyses de chaque partie capturée en une chronologie de match.

    ``captures`` : ``[{part, offset_s, vision: dict|None, automatic: dict|None}]`` (forme du snapshot,
    instants relatifs à la vidéo de la partie). Rien n'est inventé : durées/échantillons additionnés,
    instants décalés du début connu de la partie, limites étiquetées « Partie n », parties non capturées
    nommées. Les candidats restent des candidats à vérifier.
    """
    captures = sorted((c for c in captures or [] if c.get("vision") or c.get("automatic")),
                      key=lambda c: int(c.get("part") or 0))
    vision_parts = [c for c in captures if (c.get("vision") or {}).get("available")]
    auto_parts = [c for c in captures if (c.get("automatic") or {}).get("available")]
    captured = sorted({int(c["part"]) for c in captures})
    missing = [n for n in range(1, int(total_parts or 0) + 1) if n not in captured]
    from services.accords import pl
    n_cap = len(captured)
    head = (f"Rapport automatique agrégé de {n_cap} {pl(n_cap, 'partie YouTube capturée', 'parties YouTube capturées')} "
            f"séparément "
            f"({', '.join(str(n) for n in captured)}) ; instants recalés sur la chronologie du match.")
    if missing:
        head += f" Parties non capturées : {', '.join(str(n) for n in missing)} — non mesurées, pas zéro."

    def joined(rows, key):
        values = []
        for c in rows:
            value = str((c.get("vision") or {}).get(key) or "")
            if value and value not in values:
                values.append(value)
        return " / ".join(values)

    vision = {
        "available": bool(vision_parts),
        "engine": joined(vision_parts, "engine"),
        "duration_seconds": round(sum(float(c["vision"].get("duration_seconds") or 0) for c in vision_parts), 3),
        "sample_count": sum(int(c["vision"].get("sample_count") or 0) for c in vision_parts),
        "video_type": joined(vision_parts, "video_type"),
        "confidence": joined(vision_parts, "confidence"),
        "active_seconds": round(sum(float(c["vision"].get("active_seconds") or 0) for c in vision_parts), 3),
        "active_windows": [], "interesting_moments": [], "limitations": [head],
        "contact_sheet_file": "",
    }
    for c in vision_parts:
        v, part, offset = c["vision"], int(c["part"]), float(c.get("offset_s") or 0)
        vision["active_windows"] += _shift(v.get("active_windows") or [], offset, part)
        vision["interesting_moments"] += _shift(v.get("interesting_moments") or [], offset, part)
        vision["limitations"] += _label(v.get("limitations"), part)
        vision["contact_sheet_file"] = v.get("contact_sheet_file") or vision["contact_sheet_file"]

    automatic = {
        "available": bool(auto_parts),
        "engine": " / ".join(dict.fromkeys(str(c["automatic"].get("engine") or "") for c in auto_parts if
                                           c["automatic"].get("engine"))),
        "summary": {}, "periods": [], "observations": [], "limitations": [head] if auto_parts else [],
        "candidates": [],
    }
    reasons = []
    readings: dict[int, tuple[float, list[dict]]] = {}
    durations = {}  # P1-2250 : durée capturée de chaque partie (vision), pour borner le passage revu
    for c in vision_parts:
        try:
            durations[int(c["part"])] = float(c["vision"].get("duration_seconds") or 0) or None
        except (TypeError, ValueError):
            pass
    for c in auto_parts:
        a, part, offset = c["automatic"], int(c["part"]), float(c.get("offset_s") or 0)
        periods = _shift(a.get("periods") or [], offset, part)
        for p in periods:
            if isinstance(p, dict):
                name = p.get("label") or p.get("name")
                if name in (None, "") and p.get("period") not in (None, ""):
                    # P3-2772 : numéro de période seul (« Partie 1 · 1 », lu comme un nombre) → « Partie 1 · P1 »
                    per = p.get("period")
                    name = f"P{per}" if isinstance(per, int) and not isinstance(per, bool) else per
                p["label"] = f"Partie {part} · {name}" if name not in (None, "") else f"Partie {part}"
        automatic["periods"] += periods
        readings[part] = (offset, _shift(a.get("observations") or [], offset, part))
        automatic["observations"] += readings[part][1]
        automatic["candidates"] += _shift(a.get("candidates") or [], offset, part)
        automatic["limitations"] += _label(a.get("limitations"), part)
        reason = (a.get("summary") or {}).get("ocr_reason")
        if reason:
            reasons.append(reason)
    for part, (offset, rows) in readings.items():  # P1-865
        if part - 1 in readings:
            automatic["candidates"] += junction_candidates(readings[part - 1][1], rows, offset, (part - 1, part),
                                                           automatic["candidates"], period_s=period_s)
    for key in ("periods", "observations", "candidates"):
        automatic[key].sort(key=lambda r: float(r.get("second", r.get("start", 0)) or 0) if isinstance(r, dict) else 0)
    automatic["candidates"] = _drop_spikes_across_parts(automatic["observations"], automatic["candidates"])
    automatic["candidates"] = _drop_disproved_goals_across_parts(automatic["observations"], automatic["candidates"])
    automatic["candidates"], overlap_notes = _drop_overlap_duplicates(automatic["candidates"])
    automatic["limitations"] += overlap_notes
    from services.analysis_diagnostics import _junction_clock_reversal, mark_refilmed_observations
    for part, (offset, rows) in sorted(readings.items()):
        if part - 1 not in readings:
            continue
        before = [r for r in readings[part - 1][1] if isinstance(r, dict) and not r.get("is_replay")]
        after = [r for r in rows if isinstance(r, dict) and not r.get("is_replay")]
        lap, how = measured_overlap(before, after), "même chrono du tableau lu aux deux bouts"
        if lap is None:
            # P1-1544 (comme P2-1542 pour les fichiers importés) : lectures trop espacées pour 3 chronos communs ; le chrono
            # qui RECULE à la jonction, dans la même période, mesure le recouvrement.
            lap = _junction_clock_reversal(before, after, offset - readings[part - 1][0])
            how = "chrono du tableau qui recule à la jonction, dans la même période"
        if lap is None:
            continue
        mins = f"{int(lap) // 60} min {int(lap) % 60:02d} s" if lap >= 60 else f"{lap:.0f} s"
        # P3-2220 (comme P3-2212 pour les fichiers) : la vidéo reprend dès le DÉBUT de la précédente (toute la vidéo
        # précédente est revue) : même lien capturé deux fois ? — avant, seul « reprend environ 1 min 30 s avant la fin ».
        from_start = lap >= offset - readings[part - 1][0] - 3
        whole = (f" ; elle reprend dès le début de la vidéo {part - 1} : même vidéo capturée deux fois ?" if from_start
                 else "")
        # P1-2250 (sonde 665 `--lien-doublon --recapture courte-apres`) : capture précédente arrêtée avant la fin de son lien
        # (0:28 sur 1:30) : seul ce qu'elle a capturé est revu ; avant, toute la vidéo suivante (90 s) passait pour revue,
        # ses lectures nouvelles (1–0 lu ensuite) étaient ignorées : « dernier score relu 0–0 », but codé « pas relu ».
        prev_offset, prev_rows = readings[part - 1]
        times = sorted(float(r.get("second") or 0) for r in prev_rows if isinstance(r, dict))
        steps = sorted(b - a for a, b in zip(times, times[1:]) if b > a)
        step = steps[len(steps) // 2] if steps else 0.0
        prev_dur = durations.get(part - 1)
        # fin de la capture précédente : sa durée (vision) si connue, sinon sa dernière lecture + l'écart entre lectures
        prev_end = prev_offset + prev_dur if prev_dur else (times[-1] + step if times else prev_offset)
        margin = 3.0 if prev_dur else max(10.0, 3 * step)
        refilmed = min(lap, max(0.0, prev_end + lap - offset)) if prev_end < offset - margin else None
        part_txt = ""
        if refilmed is not None:
            seen = prev_end - prev_offset
            part_txt = (f" ; seules les {int(seen) // 60}:{int(seen) % 60:02d} capturées de la vidéo {part - 1} sont revues, "
                        f"la suite de la vidéo {part} est nouvelle")
        automatic["limitations"].append(
            f"Recouvrement mesuré : la vidéo {part} reprend environ {mins} avant la fin de la vidéo {part - 1} ({how}{whole}{part_txt}). "
            f"Ses instants sont comptés après la fin de la vidéo {part - 1} : retirer environ {mins} "
            f"pour l'heure de jeu réelle ; durées analysées additionnées en double sur ce passage. Les lectures du tableau "
            f"du passage revu (début de la vidéo {part}) ne servent pas aux contrôles du codage.")
        automatic.setdefault("overlaps", []).append({"parts": [part - 1, part], "seconds": lap})
        automatic.setdefault("overlap_windows", []).append({  # P1-1544 : fenêtre du passage revu (chronologie du match)
            "parts": [part - 1, part], "seconds": lap, "junction_second": offset,
            "method": "same_clock" if how.startswith("même") else "reversal", "kind": "youtube",
            **({"from_start": True} if from_start else {}),
            **({"refilmed_seconds": round(refilmed, 3), "shift": lap, "previous_captured_s": round(prev_end - prev_offset, 3)}
               if refilmed is not None else {})})
    if automatic.get("overlap_windows"):
        # P1-1544 (comme P1-1534) : le score revu au début de la vidéo suivante (redescendu puis remonté) n'est plus pris
        # pour un nouveau but au tableau (« but oublié au codage », déroulé coupé) : lectures marquées comme une relecture.
        automatic["observations"] = mark_refilmed_observations(automatic["observations"], automatic["overlap_windows"])
    automatic["summary"] = {
        "capture_parts": [{"part": int(c["part"]), "offset_s": float(c.get("offset_s") or 0),
                           "summary": (c.get("automatic") or {}).get("summary") or {}} for c in auto_parts],
    }
    # Raison « score illisible » gardée seulement si AUCUNE partie n'a d'observation de score.
    if reasons and not automatic["observations"]:
        automatic["summary"]["ocr_reason"] = reasons[-1]
    return {"vision": vision, "automatic": automatic, "parts": captured, "missing_parts": missing}


def next_capture_step(parts: list[dict]) -> dict | None:
    """Prochaine partie YouTube à capturer (enchaînement des captures, P2-23).

    ``parts`` : éléments de la page résultat (``number``, ``start_s`` — None si début non calé —, ``capture``).
    Renvoie la première partie sans capture (ou dont la capture terminée n'a produit aucune analyse, ``retry``, P2-1226) :
    ``{"number", "ready"}`` (+ ``"retry": True`` dans ce dernier cas) où ``ready`` indique si son début est
    calé (sinon, il faut d'abord ouvrir les parties précédentes pour relever leur durée). None si toutes les
    parties sont capturées, ou si aucune ne l'est encore (rien à enchaîner : le lien par partie suffit).
    """
    if not parts or not any(p.get("capture") for p in parts):
        return None
    for p in parts:
        capture = p.get("capture")
        if not capture:
            return {"number": int(p["number"]), "ready": p.get("start_s") is not None}
        if capture.get("finished_empty"):
            # P2-1226 : capture terminée sans AUCUNE analyse (rien mesuré) : la partie n'est pas « capturée » — la
            # recapturer est l'étape suivante (avant : comptée capturée, « Les N parties sont capturées »).
            return {"number": int(p["number"]), "ready": p.get("start_s") is not None, "retry": True}
    return None


def capture_button(match_id: int, parts: list[dict]) -> dict | None:
    """Bouton principal de capture d'un match en plusieurs liens YouTube (P2-1225).

    Rien capturé : partie 1. Partie suivante calée : cette partie. Partie suivante NON calée, ou toutes les parties
    capturées : renvoi vers la liste des parties (avant P2-1225, le bouton proposait alors « Capturer la partie 1 »,
    c.-à-d. de recapturer une partie déjà capturée en la présentant comme l'étape suivante).
    Renvoie ``{"href", "label", "part"}`` (``part`` None pour le renvoi vers la liste) ; None sans parties.
    """
    if not parts:
        return None
    base = f"/matches/{int(match_id)}/analysis"
    if not any(p.get("capture") for p in parts):
        return {"href": f"{base}/browser-capture?partie=1", "part": 1,
                "label": "Capturer la partie 1 (partage d’onglet, sur ordinateur)"}
    step = next_capture_step(parts)
    if step is None:
        return {"href": f"{base}/result#youtubeParts", "part": None,
                "label": f"Les {len(parts)} parties sont capturées · recapturer une partie (liste des parties)"}
    if step["ready"] and step.get("retry"):
        return {"href": f"{base}/browser-capture?partie={step['number']}", "part": step["number"],
                "label": f"Recapturer la partie {step['number']} (capture précédente sans mesure)"}
    if step["ready"]:
        return {"href": f"{base}/browser-capture?partie={step['number']}", "part": step["number"],
                "label": f"Capturer la partie {step['number']} (partage d’onglet, sur ordinateur)"}
    return {"href": f"{base}/result#youtubeParts", "part": None,
            "label": f"Partie {step['number']} pas encore calée · voir la liste des parties"}
