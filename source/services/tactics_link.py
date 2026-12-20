"""Analyse tactique Tracking 3D rattachée à un match (P2-25) — partie pure (aucune base, aucun FastAPI).

Le Tracking 3D (``tracking3d_routes``) produit, pour une tâche terminée, ``resultats/tactique.json`` et
``resultats/rapport_tactique.html``. Rattachée à un match, cette analyse est résumée dans le rapport statistique
et jointe à l'export. Ce sont des mesures automatiques (positions estimées, situations déduites) : toujours
présentées « à vérifier », jamais comme des faits ; une valeur absente est écrite absente.
"""
from __future__ import annotations

from html import escape

MAX_OBSERVATIONS = 12


def summarize(tactique: dict | None) -> dict | None:
    """Résumé lisible de ``tactique.json`` (None si illisible ou sans contenu exploitable)."""
    if not isinstance(tactique, dict):
        return None
    observations = [str(o) for o in (tactique.get("observations") or []) if str(o).strip()]
    teams = {}
    for name, res in (tactique.get("equipes") or {}).items():
        if not isinstance(res, dict):
            continue
        systems = [s for s in (res.get("systemes_defensifs") or []) if isinstance(s, dict) and s.get("systeme")]
        situations = res.get("situations_attaque_pct") if isinstance(res.get("situations_attaque_pct"), dict) else {}
        teams[str(name)] = {
            "systemes_defensifs": [(str(s["systeme"]), s.get("part_pct")) for s in systems[:3]],
            "situations_attaque_pct": {str(k): v for k, v in list(situations.items())[:5]},
            # P1-220 : durée d'attaque placée adverse sur laquelle les parts sont calculées (None = non notée).
            "systemes_duree_s": res.get("systemes_defensifs_duree_s")
            if isinstance(res.get("systemes_defensifs_duree_s"), (int, float)) else None,
        }
    coverage = tactique.get("couverture_pct")
    if not observations and not teams:
        return None
    return {"observations": observations[:MAX_OBSERVATIONS], "observations_total": len(observations),
            "couverture_pct": coverage if isinstance(coverage, (int, float)) else None, "equipes": teams}


def _pct(value) -> str:
    return f"{float(value):.0f} %" if isinstance(value, (int, float)) else "non mesuré"


def section_html(summary: dict, *, job_title: str, job_url: str, report_url: str | None) -> str:
    """Section ``#tactique`` du rapport statistique (HTML échappé)."""
    coverage = summary.get("couverture_pct")
    head = (f'<section id="tactique"><h2>Analyse tactique (Tracking 3D)</h2>'
            f'<p class="sub">Analyse automatique « {escape(job_title or "sans titre")} » rattachée à ce match : '
            f'positions estimées par la vidéo, situations et systèmes déduits — <b>à vérifier</b>, jamais des faits. '
            f'Couverture : {_pct(coverage)} du temps analysé.'
            + (" Couverture faible : conclusions provisoires." if isinstance(coverage, (int, float)) and coverage < 50 else "")
            + "</p>")
    obs = summary.get("observations") or []
    body = ("<h3>Observations</h3><ul>" + "".join(f"<li>{escape(o)}</li>" for o in obs) + "</ul>") if obs else \
        "<p>Aucune observation produite (données insuffisantes).</p>"
    more = summary.get("observations_total", 0) - len(obs)
    if more > 0:
        body += f'<p class="sub">… et {more} {"autre" if more < 2 else "autres"} dans le rapport tactique complet.</p>'
    rows = ""
    for team, res in (summary.get("equipes") or {}).items():
        systems = ", ".join(f"{escape(n)} ({_pct(p)})" for n, p in res["systemes_defensifs"]) or "non mesuré"
        dur = res.get("systemes_duree_s")
        if res["systemes_defensifs"] and isinstance(dur, (int, float)):
            systems += f' <span class="sub">(sur {float(dur):.0f} s analysées)</span>'
        situations = ", ".join(f"{escape(k)} {_pct(v)}" for k, v in res["situations_attaque_pct"].items()) or "non mesuré"
        rows += f'<tr><td>{escape(team)}</td><td style="text-align:left">{systems}</td><td style="text-align:left">{situations}</td></tr>'
    if rows:
        body += ('<table><thead><tr><th>Équipe</th><th style="text-align:left">Systèmes défensifs observés</th>'
                 '<th style="text-align:left">Situations d\'attaque (part du temps)</th></tr></thead><tbody>'
                 + rows + "</tbody></table>")
    links = f'<a href="{escape(job_url)}">Ouvrir l\'analyse Tracking 3D</a>'
    if report_url:
        links += f' · <a href="{escape(report_url)}">Télécharger le rapport tactique complet (3D, cartographies)</a>'
    return head + body + f"<p>{links}</p></section>"


MAX_ACTIONS = 200
ACTION_COLUMNS = ["t_fichier", "t_youtube", "type", "equipe", "acteur", "receveur", "bonnet_gemini", "source",
                  "confiance", "cadre", "vitesse_kmh", "preuve"]
SOURCE_LABELS = {"both": "suivi + Gemini", "tracking": "suivi", "gemini": "Gemini"}


def _clock(seconds) -> str:
    if not isinstance(seconds, (int, float)):
        return "–"
    t = int(max(0.0, float(seconds)))  # P3-377 : « h:mm:ss » dès une heure de vidéo
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def _confidence(value) -> str:
    return f"{float(value):.2f}".replace(".", ",") if isinstance(value, (int, float)) else "non renseignée"


def actions_csv(events: list[dict]) -> str:
    """Actions détectées (fusion suivi / Gemini) en CSV « ; » pour l'export — candidates à vérifier."""
    import csv
    import io
    buf = io.StringIO()
    wr = csv.DictWriter(buf, fieldnames=ACTION_COLUMNS, delimiter=";", extrasaction="ignore")
    wr.writeheader()
    from analytics.csv_safe import safe_dict

    def cell(v):
        # P3-614 : « ; » + BOM = Excel français, qui lit « 75.5 » comme une date ou du texte : virgule décimale.
        return "" if v is None else format(v, "g").replace(".", ",") if isinstance(v, float) else v
    for e in events:
        # P1-615 : preuve / acteur / équipe (texte IA ou suivi) jamais exécutés comme formules à l'ouverture (P1-163).
        wr.writerow(safe_dict({k: cell(e.get(k)) for k in ACTION_COLUMNS}
                              | {"source": SOURCE_LABELS.get(e.get("source"), e.get("source") or "")}))
    return buf.getvalue()


def actions_html(events: list[dict], *, job_url: str, teams: dict | None = None) -> str:
    """Section ``#actionsAuto`` : actions détectées automatiquement (Tracking 3D et/ou Gemini) — candidates."""
    if not events:
        return ""
    shown = events[:MAX_ACTIONS]
    rows = "".join(
        f"<tr><td>{_clock(e.get('t_youtube') if e.get('t_youtube') is not None else e.get('t_fichier'))}</td>"
        f"<td style=\"text-align:left\">{escape(str(e.get('type') or ''))}</td>"
        f"<td style=\"text-align:left\">{escape(_team(e, teams) or 'indéterminée')}</td>"
        f"<td>{escape(str(e.get('acteur') or e.get('bonnet_gemini') or '–'))}</td>"
        f"<td>{escape(SOURCE_LABELS.get(e.get('source'), str(e.get('source') or '')))}</td>"
        f"<td>{_confidence(e.get('confiance'))}</td></tr>"
        for e in shown)
    more = (f'<p class="sub">{len(shown)} premières sur {len(events)} ; liste complète dans l\'export '
            f'(09_tactique/actions_detectees.csv).</p>') if len(events) > len(shown) else ""
    return (f'<section id="actionsAuto"><h2>Actions détectées automatiquement (candidates à vérifier)</h2>'
            f'<p class="sub">{len(events)} {"action proposée" if len(events) < 2 else "actions proposées"} par l\'analyse Tracking 3D / Gemini rattachée : '
            f'<b>candidats à vérifier</b>, jamais comptés dans les statistiques codées ci-dessus. Instant = chronologie '
            f'de la vidéo analysée (lien YouTube si connu). Équipe suivie de « nom Tracking 3D » : correspondance avec les '
            f'équipes du match non précisée (à régler dans Suivi vidéo).</p>'
            f'<table><thead><tr><th>Instant</th><th style="text-align:left">Action</th><th style="text-align:left">Équipe</th>'
            f'<th>Joueuse / bonnet</th><th>Source</th><th>Confiance</th></tr></thead><tbody>{rows}</tbody></table>{more}'
            f'<p><a href="{escape(job_url)}#fusion">Revoir et corriger dans l\'analyse Tracking 3D</a></p></section>')


# --------------------------------------------------------------------------- chronologie du match (P2-27)

MAX_OFFSET_S = 4 * 3600


def parse_offset(raw) -> float | None:
    """Décalage saisi (secondes, virgule acceptée) ; '' = None ; ValueError si illisible ou hors ±4 h."""
    text = str(raw or "").strip().replace(",", ".")
    if not text:
        return None
    value = float(text)  # ValueError si illisible
    if value != value or abs(value) > MAX_OFFSET_S:
        raise ValueError("décalage hors limites")
    return round(value, 2)


def timeline_alignment(*, offset_s=None, match_youtube_id: str = "", job_youtube_id: str = "",
                       youtube_parts: list[dict] | None = None, same_match_file: bool = False) -> dict:
    """Comment placer les actions de la tâche sur la vidéo du match.

    - décalage saisi : instant match = instant de la tâche (temps YouTube s'il est connu, sinon temps du fichier) + décalage ;
    - sinon, tâche lancée sur la vidéo importée actuelle du match (``same_match_file``, P2-717) : même fichier, instant
      match = instant du fichier ;
    - sinon, même vidéo YouTube qu'une partie du match (``youtube_parts`` : video_id, start_s connu) : temps YouTube +
      début de la partie ; une partie dont le début n'est pas calé = non aligné ;
    - sinon, même vidéo YouTube que le lien du match : instant match = temps YouTube de l'action ;
    - sinon : non aligné (jamais deviné) — les actions restent listées sans instant du match.
    """
    if isinstance(offset_s, (int, float)):
        return {"mode": "offset", "offset_s": float(offset_s),
                "label": f"décalage saisi ({float(offset_s):+.1f} s)"}
    if same_match_file:
        return {"mode": "same_file", "offset_s": 0.0, "label": "même fichier que la vidéo importée du match"}
    if job_youtube_id:
        for number, part in enumerate(youtube_parts or [], start=1):
            if part.get("video_id") != job_youtube_id:
                continue
            start = part.get("start_s")
            if isinstance(start, (int, float)):
                return {"mode": "same_youtube", "offset_s": float(start),
                        "label": f"même vidéo YouTube que la partie {number} du match (début à {_clock(start)})"}
            return {"mode": "none", "offset_s": None,
                    "label": f"non aligné : début de la partie {number} non calé (durées des parties précédentes "
                             f"inconnues) — ou saisir le décalage dans Suivi vidéo"}
    if match_youtube_id and match_youtube_id == job_youtube_id:
        return {"mode": "same_youtube", "offset_s": 0.0, "label": "même vidéo YouTube que le match"}
    return {"mode": "none", "offset_s": None,
            "label": "non aligné : saisir le décalage dans Suivi vidéo › Analyse Tracking 3D"}


def team_map(team_a_is, match_names: tuple[str, str]) -> dict:
    """Équipe 'A'/'B' de l'analyse Tracking 3D → nom d'équipe du match, seulement si la correspondance est précisée."""
    if team_a_is not in ("A", "B"):
        return {}
    first, second = (match_names if team_a_is == "A" else (match_names[1], match_names[0]))
    return {"A": str(first), "B": str(second)}


def _team(e: dict, teams: dict | None) -> str:
    mapped = (teams or {}).get(e.get("team"))
    if mapped:
        return mapped
    name = str(e.get("equipe") or "")
    if not name or e.get("team") not in ("A", "B"):
        return name  # « Indéterminée » ou vide : pas un nom d'équipe
    return f"{name} (nom Tracking 3D)"


def timeline_rows(events: list[dict] | None, alignment: dict, teams: dict | None = None) -> list[dict]:
    """Actions détectées → lignes « auto_actions » de ``unified_timeline`` (candidates, jamais comptées).

    ``second`` = instant dans la vidéo du match, ou None quand l'alignement est inconnu (l'instant propre à la tâche
    est alors écrit dans le détail)."""
    rows = []
    mode = alignment.get("mode")
    for e in events or []:
        t_yt, t_file = e.get("t_youtube"), e.get("t_fichier")
        ref = t_yt if isinstance(t_yt, (int, float)) else t_file if isinstance(t_file, (int, float)) else None
        second = None
        if mode == "offset" and ref is not None:
            second = ref + float(alignment["offset_s"])
        elif mode == "same_file" and isinstance(t_file, (int, float)):
            second = float(t_file)  # P2-717 : temps du fichier = temps de la vidéo du match (pas le temps YouTube)
        elif mode == "same_youtube" and isinstance(t_yt, (int, float)):
            second = float(t_yt) + float(alignment.get("offset_s") or 0.0)
        if second is not None and second < 0:
            second = None  # avant le début de la vidéo du match : décalage incohérent pour cette action
        detail = [SOURCE_LABELS.get(e.get("source"), str(e.get("source") or "")) or "Tracking 3D",
                  f"confiance {_confidence(e.get('confiance'))}"]
        if second is None and ref is not None:
            detail.append(f"instant dans l'analyse Tracking 3D {_clock(ref)} — {alignment.get('label', 'non aligné')}")
        rows.append({"second": second, "action": str(e.get("type") or ""),
                     "team": _team(e, teams),
                     "who": str(e.get("acteur") or e.get("bonnet_gemini") or ""),
                     "detail": " · ".join(x for x in detail if x)})
    return rows
