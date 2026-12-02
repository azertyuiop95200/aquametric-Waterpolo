"""Passes spécialisées du moteur vidéo (R25).

Quand le modèle doit tout décrire en même temps, il ne relève que les actions les plus visibles
(tirs, buts, arrêts) : presque aucune passe, peu de sanctions et jamais de numéro de bonnet.
On lui repose donc des questions plus simples, chacune sur le même intervalle ou sur un court
extrait :

* « discipline » (existante, R20) : uniquement les décisions arbitrales ;
* « passing »   : uniquement les passes de balle, pertes, interceptions et ballons au centre,
  avec une cadence d'images plus élevée ; elle remplace les passes de la passe principale sur
  l'intervalle qu'elle couvre (pas de double comptage) ;
* « focus »     : après la passe principale, un extrait de ~9 s autour de chaque moment clé
  (buts, sanctions, tirs) à 5 images/s, avec une seule question : quel est le numéro de bonnet
  de l'actrice ? La réponse complète l'action existante ; elle ne crée jamais d'action.

Réglages (Render, sans code) :
  AQUAMETRIC_DISCIPLINE_PASS=1   passe sanctions (déjà utilisée)
  AQUAMETRIC_PASSING_PASS=1      passe « passes de balle » (défaut : activée)
  AQUAMETRIC_FOCUS_PASS=1        lecture ciblée des bonnets (défaut : activée)
  AQUAMETRIC_FOCUS_MAX=40        nombre maximal d'extraits ciblés par vidéo
Coût d'un match de 73 min (séquences de 60 s) : 73 requêtes par passe + 40 extraits.
"""
from __future__ import annotations

import os
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SHOT_TYPES = {"goal", "shot_on_target", "shot_off_target", "shot_blocked", "shot_unknown"}
PASS_FAMILY = {"pass_complete", "bad_pass", "pass_unknown", "assist", "key_pass"}
PASSING_TYPES = PASS_FAMILY | {"interception", "turnover", "centre_touch", "touch", "action_created"}
DISCIPLINE_KEEP = {"timeout", "foul", "exclusion_earned", "exclusion_committed", "penalty_earned",
                   "penalty_committed", "power_play_start", "penalty_kill_start"}
# Moments clés dont l'actrice doit être identifiée, par priorité.
FOCUS_PRIORITY = {"goal": 0, "exclusion_committed": 1, "penalty_committed": 1, "assist": 2,
                  "shot_on_target": 3, "shot_off_target": 3, "shot_blocked": 3, "shot_unknown": 4,
                  "interception": 5, "turnover": 5, "foul": 6}
FOCUS_BEFORE, FOCUS_AFTER = 6.0, 3.0


def _flag(name: str, default: str) -> bool:
    return os.getenv(name, default).strip() not in {"0", "false", "no", ""}


def discipline_enabled() -> bool:
    return _flag("AQUAMETRIC_DISCIPLINE_PASS", "0")


def passing_enabled() -> bool:
    return _flag("AQUAMETRIC_PASSING_PASS", "1")


def focus_enabled() -> bool:
    return _flag("AQUAMETRIC_FOCUS_PASS", "1")


def focus_limit() -> int:
    try:
        return max(0, min(120, int(os.getenv("AQUAMETRIC_FOCUS_MAX", "40"))))
    except ValueError:
        return 40


def plan_extra_passes(plan: list[dict]) -> list[dict]:
    """Ajoute, pour chaque intervalle principal, les passes spécialisées activées."""
    base = [s for s in plan if not s.get("pass")]
    index = max((s["index"] for s in plan), default=-1) + 1
    extra = []
    for kind, on in (("discipline", discipline_enabled()), ("passing", passing_enabled())):
        if not on:
            continue
        for main in base:
            extra.append(dict(main, index=index, status="pending", **{"pass": kind}))
            index += 1
    for seg in extra:
        seg.pop("result", None)
        seg.pop("error", None)
        seg.pop("error_code", None)
    return plan + extra


def passing_prompt(team: str, opponent: str) -> str:
    return f"""Tu analyses la circulation du ballon dans un match de water-polo. Équipe suivie : {team!r}.
Adversaire : {opponent!r}. Regarde TOUTE la séquence et liste UNIQUEMENT :
- chaque passe : pass_complete (réceptionnée par une partenaire), bad_pass (ratée, hors de portée,
  interceptée), pass_unknown (lâcher vu, réception masquée), assist (passe suivie immédiatement d'un
  but) ; une passe = une action, au moment du lâcher ;
- interception (side = équipe qui récupère), turnover (perte sans passe : ballon tombé, faute
  technique, chrono de possession ; side = équipe qui perd), centre_touch (ballon reçu par la
  pointe/centre devant le but).
Un match contient plusieurs centaines de passes : relève-les toutes, y compris les passes courtes
au périmètre, les remises après une relance de la gardienne et les passes en contre-attaque.
side se justifie dans team_evidence par la couleur du bonnet ou le sens d'attaque. cap_number et
receiver_cap_number seulement si le numéro est lisible. Renseigne aussi scoreboard et state.
Ne relève ni tir ni sanction (une autre analyse s'en charge). Textes en français.
Types autorisés : {', '.join(sorted(PASSING_TYPES))}.
"""


def prompt_for(kind: str | None, team: str, opponent: str) -> str:
    from services.video_action_schema import discipline_prompt, extraction_prompt
    if kind == "discipline":
        return discipline_prompt(team, opponent)
    if kind == "passing":
        return passing_prompt(team, opponent)
    return extraction_prompt(team, opponent)


def filter_pass_actions(kind: str | None, actions: list[dict]) -> list[dict]:
    """Ne garde que ce que la passe spécialisée est chargée de voir."""
    if kind == "discipline":
        return [a for a in actions if a["event_type"] in DISCIPLINE_KEEP or (
            a["event_type"] in SHOT_TYPES and (a.get("shot_type") == "penalty" or a.get("zone") == "penalty"))]
    if kind == "passing":
        return [a for a in actions if a["event_type"] in PASSING_TYPES]
    return actions


# --- Lecture ciblée des bonnets ------------------------------------------------------------

class FocusReading(BaseModel):
    model_config = ConfigDict(extra="ignore")
    found: bool = False
    cap_number: int | None = Field(default=None, ge=1, le=30)
    side: Literal["for", "against", "unknown"] = "unknown"
    cap_colour: Literal["white", "blue", "red", "black", "yellow", "green", "other", "unknown"] = "unknown"
    confidence: float = Field(default=0, ge=0, le=1)
    evidence: str = Field(default="", max_length=400)


def focus_prompt(team: str, opponent: str, target: dict, local_second: float) -> str:
    from services.video_action_schema import EVENT_LABELS
    label = EVENT_LABELS.get(target.get("event_type"), target.get("event_type"))
    side = {"for": team, "against": opponent}.get(target.get("side"), "équipe à déterminer")
    return f"""Extrait court d'un match de water-polo ({team!r} contre {opponent!r}).
Vers {local_second:.1f} s de cet extrait se produit : « {label} » ({side}).
Question unique : quel est le NUMÉRO DE BONNET de la joueuse qui réalise cette action (la
tireuse pour un tir ou un but, la passeuse pour une passe, la joueuse sanctionnée pour une
exclusion ou un penalty commis) ? Suis-la image par image avant et après l'action : le numéro
est souvent lisible sur le côté du bonnet quand elle tourne la tête, sort de l'eau ou nage vers
la zone de rentrée. Ne devine jamais : si aucun chiffre n'est lisible, found=false.
Réponds UNIQUEMENT par un objet JSON :
{{"found": true, "cap_number": 7, "side": "for|against|unknown", "cap_colour": "white|blue|red|black|yellow|green|other|unknown",
"confidence": 0.8, "evidence": "ce qui permet de lire le numéro, en français"}}
"""


def parse_focus(text: str) -> dict:
    from services.video_action_schema import _json_text
    raw = _json_text(text)
    if not isinstance(raw, dict):
        raise ValueError("objet JSON attendu")
    data = dict(raw)
    if not isinstance(data.get("cap_number"), int) or not 1 <= data["cap_number"] <= 30:
        data["cap_number"] = None
    for key, allowed in (("side", {"for", "against", "unknown"}),
                         ("cap_colour", {"white", "blue", "red", "black", "yellow", "green", "other", "unknown"})):
        if data.get(key) not in allowed:
            data[key] = "unknown"
    try:
        data["confidence"] = min(1.0, max(0.0, float(data.get("confidence") or 0)))
    except (TypeError, ValueError):
        data["confidence"] = 0.0
    data["evidence"] = str(data.get("evidence") or "")[:400]
    reading = FocusReading.model_validate(data).model_dump()
    if reading["cap_number"] is None or not reading["evidence"].strip():
        reading["found"], reading["cap_number"] = False, None
    return reading


def focus_segments(plan: list[dict], duration: float | None = None, limit: int | None = None) -> list[dict]:
    """Extraits ciblés autour des moments clés encore sans numéro de bonnet."""
    limit = focus_limit() if limit is None else limit
    if limit <= 0:
        return []
    candidates = []
    for seg in plan:
        if seg.get("status") != "complete" or seg.get("pass") == "focus":
            continue
        payload = seg.get("result") or {}
        if payload.get("scene") not in {"water_polo", "mixed"} or payload.get("state") in {"break", "pre_match", "post_match"}:
            continue
        for a in payload.get("actions") or []:
            kind = a.get("event_type")
            if kind not in FOCUS_PRIORITY or a.get("cap_number") or a.get("is_replay") or (a.get("confidence") or 0) < .65:
                continue
            candidates.append((FOCUS_PRIORITY[kind], float(a["second"]), kind, a.get("side", "unknown")))
    chosen = []
    for prio, second, kind, side in sorted(candidates):
        if any(abs(second - c["second"]) < 2.5 and c["event_type"] == kind for c in chosen):
            continue
        chosen.append({"second": second, "event_type": kind, "side": side})
        if len(chosen) >= limit:
            break
    index = max((s["index"] for s in plan), default=-1) + 1
    out = []
    for target in sorted(chosen, key=lambda c: c["second"]):
        start = max(0.0, target["second"] - FOCUS_BEFORE)
        end = target["second"] + FOCUS_AFTER
        if duration:
            end = min(float(duration), end)
        if end - start < 2:
            continue
        out.append({"index": index, "pass": "focus", "target": target, "status": "pending",
                    "start": round(start, 3), "end": round(end, 3), "clip_start": round(start, 3),
                    "clip_end": round(end, 3), "capture_start": round(start, 3),
                    "capture_duration": round(end - start, 3), "pane": 0, "panes": 1, "rate": 1.0})
        index += 1
    return out


def apply_specialist_passes(rows: list[dict], segments: list[dict]) -> tuple[list[dict], dict]:
    """Fusionne les passes spécialisées dans les actions de la passe principale."""
    stats = {"passes_remplacees": 0, "passes_specialisees": 0, "bonnets_lus": 0, "extraits_cibles": 0,
             "extraits_sans_numero": 0}
    covered = [(s["start"], s["end"]) for s in segments
               if s.get("pass") == "passing" and s.get("status") == "complete"]
    if covered:
        for a in rows:
            if a.get("source_pass", "main") == "main" and a["event_type"] in PASS_FAMILY \
                    and any(st <= a["second"] < en for st, en in covered) and a.get("counted"):
                a["counted"], a["conflict"] = False, "Passe recomptée par l'analyse dédiée aux passes."
                stats["passes_remplacees"] += 1
        stats["passes_specialisees"] = sum(1 for a in rows if a.get("source_pass") == "passing" and a.get("counted")
                                           and a["event_type"] in PASS_FAMILY)
    for seg in segments:
        if seg.get("pass") != "focus" or seg.get("status") != "complete":
            continue
        stats["extraits_cibles"] += 1
        reading = (seg.get("result") or {}).get("focus") or {}
        target = seg.get("target") or {}
        if not reading.get("found") or reading.get("cap_number") is None or (reading.get("confidence") or 0) < .6:
            stats["extraits_sans_numero"] += 1
            continue
        match = next((a for a in sorted(rows, key=lambda a: abs(a["second"] - target.get("second", -99)))
                      if a["event_type"] == target.get("event_type") and abs(a["second"] - target.get("second", -99)) <= 1.0),
                     None)
        if match is None or match.get("cap_number"):
            continue
        if match.get("side") in {"for", "against"} and reading["side"] in {"for", "against"} and reading["side"] != match["side"]:
            continue          # contradiction d'équipe : on ne force rien
        match["cap_number"] = reading["cap_number"]
        match["identity_evidence"] = "Lecture ciblée : " + reading["evidence"]
        match["identity_source"] = "focus"
        if match.get("side") not in {"for", "against"} and reading["side"] in {"for", "against"}:
            match["side"], match["adjusted"] = reading["side"], "focus"
        if match.get("cap_colour") in (None, "unknown"):
            match["cap_colour"] = reading["cap_colour"]
        stats["bonnets_lus"] += 1
    return rows, stats
