"""Vue unique de la chronologie du match : codage, événements vérifiés et candidats vidéo.

Pur Python (aucune dépendance base de données) pour rester testable seul.
Chaque ligne garde l'étiquette de sa source : « codé » (codage statistique ou fichier
importé), « vérifié » (événement confirmé par une personne) ou « candidat à vérifier »
(détection automatique vidéo/IA non validée). Rien n'est fusionné ni dédoublonné entre
sources : deux lignes proches dans le temps restent deux lignes, c'est à la personne de
trancher. Les lignes sans instant vidéo sont placées après les autres, dans leur ordre.
"""
from __future__ import annotations

MAX_ROWS = 800

SOURCE_CODED = "codé"
SOURCE_VERIFIED = "vérifié"
SOURCE_CANDIDATE = "candidat à vérifier"


def _second(value):
    try:
        second = float(value)
    except (TypeError, ValueError):
        return None
    return second if second >= 0 else None


def unified_timeline(coded=None, verified=None, candidates=None, video_actions=None, names=None,
                     max_rows: int = MAX_ROWS, auto_actions=None) -> dict:
    """Assemble les quatre sources en une chronologie triée par instant vidéo.

    - coded : lignes de `coding_summary()['timeline']` (periode, chrono, equipe, joueur, type, issue, situation, video_s)
    - verified : `snapshot['verified_events']` (second, event_type, player, perspective, source)
    - candidates : `snapshot['automatic']['candidates']` (second, event_type, confidence_label, summary)
    - video_actions : `snapshot['video_actions']['events']` (second, label, side, identity, confidence, counted, clip_url)
    - auto_actions : actions de l'analyse Tracking 3D / Gemini rattachée, déjà alignées
      (`services.tactics_link.timeline_rows` : second|None, action, team, who, detail) — candidates
    """
    names = names or {}
    side_names = {"for": "Équipe", "against": "Adversaire", "unknown": "Équipe non déterminée"}
    rows = []
    for e in coded or []:
        detail = " · ".join(x for x in (e.get("issue") or "", e.get("situation") or "") if x)
        rows.append(dict(second=_second(e.get("video_s")), source=SOURCE_CODED,
                         action=e.get("type") or "", team=names.get(e.get("equipe"), e.get("equipe") or ""),
                         who=str(e.get("joueur") or ""), detail=detail,
                         match_time=f"P{e.get('periode')} {e.get('chrono')}", url=""))
    for e in verified or []:
        rows.append(dict(second=_second(e.get("second")), source=SOURCE_VERIFIED,
                         action=e.get("event_type") or "", team=side_names.get(e.get("perspective"), ""),
                         who=e.get("player") or "", detail=e.get("note") or "", match_time="", url=""))
    for c in candidates or []:
        label = c.get("confidence_label") or ""
        rows.append(dict(second=_second(c.get("second")), source=SOURCE_CANDIDATE,
                         action=c.get("event_type") or "", team="", who="",
                         detail=" · ".join(x for x in (c.get("summary") or "", f"confiance {label}" if label else "") if x),
                         match_time="", url=""))
    for a in video_actions or []:
        conf = a.get("confidence")
        conf_text = f"confiance {float(conf):.2f}" if isinstance(conf, (int, float)) else ""
        if not a.get("counted", True):
            conf_text = (conf_text + " · " if conf_text else "") + "non comptée (confiance faible)"
        rows.append(dict(second=_second(a.get("second")), source=SOURCE_CANDIDATE,
                         action=a.get("label") or a.get("event_type") or "",
                         team=side_names.get(a.get("side"), ""), who=a.get("identity") or "",
                         detail=conf_text, match_time="", url=a.get("clip_url") or ""))
    for a in auto_actions or []:
        rows.append(dict(second=_second(a.get("second")), source=SOURCE_CANDIDATE, action=a.get("action") or "",
                         team=a.get("team") or "", who=a.get("who") or "", detail=a.get("detail") or "",
                         match_time="", url=""))
    timed = sorted((r for r in rows if r["second"] is not None), key=lambda r: r["second"])
    untimed = [r for r in rows if r["second"] is None]
    ordered = timed + untimed
    counts = {s: sum(1 for r in rows if r["source"] == s) for s in (SOURCE_CODED, SOURCE_VERIFIED, SOURCE_CANDIDATE)}
    for r in ordered:
        s = r["second"]
        r["video_time"] = f"{int(s // 60):02d}:{int(s % 60):02d}" if s is not None else ""
    return dict(rows=ordered[:max_rows], total=len(ordered), truncated=len(ordered) > max_rows,
                counts=counts, untimed=len(untimed),
                sources=sum(1 for v in counts.values() if v))
