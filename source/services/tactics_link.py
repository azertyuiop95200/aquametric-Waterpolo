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
        body += f'<p class="sub">… et {more} autre(s) dans le rapport tactique complet.</p>'
    rows = ""
    for team, res in (summary.get("equipes") or {}).items():
        systems = ", ".join(f"{escape(n)} ({_pct(p)})" for n, p in res["systemes_defensifs"]) or "non mesuré"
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
    s = max(0.0, float(seconds))
    return f"{int(s // 60)}:{int(s % 60):02d}"


def _confidence(value) -> str:
    return f"{float(value):.2f}" if isinstance(value, (int, float)) else "non renseignée"


def actions_csv(events: list[dict]) -> str:
    """Actions détectées (fusion suivi / Gemini) en CSV « ; » pour l'export — candidates à vérifier."""
    import csv
    import io
    buf = io.StringIO()
    wr = csv.DictWriter(buf, fieldnames=ACTION_COLUMNS, delimiter=";", extrasaction="ignore")
    wr.writeheader()
    for e in events:
        wr.writerow({k: ("" if e.get(k) is None else e.get(k)) for k in ACTION_COLUMNS}
                    | {"source": SOURCE_LABELS.get(e.get("source"), e.get("source") or "")})
    return buf.getvalue()


def actions_html(events: list[dict], *, job_url: str) -> str:
    """Section ``#actionsAuto`` : actions détectées automatiquement (Tracking 3D et/ou Gemini) — candidates."""
    if not events:
        return ""
    shown = events[:MAX_ACTIONS]
    rows = "".join(
        f"<tr><td>{_clock(e.get('t_youtube') if e.get('t_youtube') is not None else e.get('t_fichier'))}</td>"
        f"<td style=\"text-align:left\">{escape(str(e.get('type') or ''))}</td>"
        f"<td style=\"text-align:left\">{escape(str(e.get('equipe') or 'indéterminée'))}</td>"
        f"<td>{escape(str(e.get('acteur') or e.get('bonnet_gemini') or '–'))}</td>"
        f"<td>{escape(SOURCE_LABELS.get(e.get('source'), str(e.get('source') or '')))}</td>"
        f"<td>{_confidence(e.get('confiance'))}</td></tr>"
        for e in shown)
    more = (f'<p class="sub">{len(shown)} premières sur {len(events)} ; liste complète dans l\'export '
            f'(09_tactique/actions_detectees.csv).</p>') if len(events) > len(shown) else ""
    return (f'<section id="actionsAuto"><h2>Actions détectées automatiquement (candidates à vérifier)</h2>'
            f'<p class="sub">{len(events)} action(s) proposée(s) par l\'analyse Tracking 3D / Gemini rattachée : '
            f'<b>candidats à vérifier</b>, jamais comptés dans les statistiques codées ci-dessus. Instant = chronologie '
            f'de la vidéo analysée (lien YouTube si connu). Équipes nommées comme dans l\'analyse Tracking 3D.</p>'
            f'<table><thead><tr><th>Instant</th><th style="text-align:left">Action</th><th style="text-align:left">Équipe</th>'
            f'<th>Joueuse / bonnet</th><th>Source</th><th>Confiance</th></tr></thead><tbody>{rows}</tbody></table>{more}'
            f'<p><a href="{escape(job_url)}#fusion">Revoir et corriger dans l\'analyse Tracking 3D</a></p></section>')
