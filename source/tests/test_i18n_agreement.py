"""Traductions côté navigateur : accords du serveur conservés, clés absentes jamais affichées.

Exécute les vrais scripts `static/i18n*.js` dans Node avec un DOM minimal.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates"
SCRIPTS = ["i18n.js", "i18n-v122.js", "i18n-v122-locales.js", "i18n-v122-chess.js", "i18n-v123.js"]

HARNESS = r"""
const fs = require('fs'); const vm = require('vm');
const [lang, scriptsJson, elemsJson, lang2] = process.argv.slice(1);
const elems = JSON.parse(elemsJson).map(e => ({
  dataset: e.ph ? {i18nPlaceholder: e.ph} : {i18n: e.key}, textContent: e.text, placeholder: e.placeholder, _attrs: e.attrs || {}, _html: e.html !== undefined,
  ...(e.html !== undefined ? {innerHTML: e.html} : {}),
  hasAttribute(n){ return n in this._attrs; }, classList: {toggle(){}},
})).map((el, i, all) => {
  // Élément avec balisage : textContent et innerHTML liés comme dans un vrai DOM.
  if (!el._html) return el;
  let html = el.innerHTML; delete el.innerHTML; delete el.textContent;
  Object.defineProperty(el, 'innerHTML', {get(){ return html; }, set(v){ html = String(v); }});
  Object.defineProperty(el, 'textContent', {get(){ return html.replace(/<[^>]*>/g, ''); }, set(v){ html = String(v).replace(/&/g,'&amp;').replace(/</g,'&lt;'); }});
  return el;
});
const queued = [];
const handlers = {};
const store = {'aquametric.language': lang};
const documentStub = {
  documentElement: {lang},
  querySelectorAll(sel){
    if (sel === '[data-i18n]') return elems.filter(e => e.dataset.i18n !== undefined);
    if (sel === '[data-i18n-placeholder]') return elems.filter(e => e.dataset.i18nPlaceholder !== undefined);
    const m = sel.match(/^\[data-i18n\^="([^"]+)"\]$/);
    return m ? elems.filter(e => (e.dataset.i18n || '').startsWith(m[1])) : [];
  },
  getElementById(){ return null; },
  addEventListener(){}, readyState: 'complete',
};
const ctx = {document: documentStub, localStorage: {getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = v; }},
  CustomEvent: function(type){ this.type = type; }, Event: function(type){ this.type = type; },
  MutationObserver: function(){ return {observe(){}}; }, setTimeout: fn => { queued.push(fn); return 0; }, console};
ctx.window = ctx;
ctx.window.addEventListener = (type, fn) => { (handlers[type] = handlers[type] || []).push(fn); };
ctx.window.dispatchEvent = ev => { for (const fn of handlers[ev.type] || []) fn(ev); };
vm.createContext(ctx);
for (const f of JSON.parse(scriptsJson)) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx, {filename: f});
const flush = () => { while (queued.length) queued.shift()(); };
flush();
if (lang2) { ctx.AquaMetricI18n.apply(lang2); flush(); }
process.stdout.write(JSON.stringify(elems.map(e => e.dataset.i18nPlaceholder !== undefined ? e.placeholder : (e._html ? e.innerHTML : e.textContent))));
"""


def _run(lang: str, elems: list[dict], then: str = "") -> list[str]:
    node = shutil.which("node")
    if not node:
        pytest.skip("node absent")
    scripts = [str(ROOT / "static" / s) for s in SCRIPTS]
    out = subprocess.run(
        [node, "-e", HARNESS, lang, json.dumps(scripts), json.dumps(elems), then],
        capture_output=True, text=True, timeout=30, check=True,
    )
    return json.loads(out.stdout)


def test_french_keeps_server_agreement_for_counters():
    # Le dictionnaire français donne un pluriel fixe (« passes enregistrées ») :
    # l'accord calculé par le serveur doit rester.
    texts = _run("fr", [{"key": "history.runs", "text": "passage enregistré", "attrs": {"data-i18n-agree": ""}}])
    assert texts == ["passage enregistré"]


def test_other_language_still_translates_counters():
    texts = _run("en", [{"key": "history.runs", "text": "passage enregistré", "attrs": {"data-i18n-agree": ""}}])
    assert texts == ["saved runs"]


def test_missing_key_never_replaces_text_with_raw_key():
    texts = _run("fr", [{"key": "review.phase_inconnue.objective", "text": "Objectif rendu par le serveur"}])
    assert texts == ["Objectif rendu par le serveur"]
    texts = _run("en", [{"key": "cle.absente.partout", "text": "Texte serveur"}])
    assert texts == ["Texte serveur"]


def test_known_key_still_applied_without_agreement_marker():
    texts = _run("en", [{"key": "history.runs", "text": "passages enregistrés"}])
    assert texts == ["saved runs"]


def test_every_server_agreed_counter_is_marked():
    """Tout libellé accordé côté serveur (`>= 2 else`) et traduit (`data-i18n`) porte `data-i18n-agree`."""
    import re

    pat = re.compile(r"<[a-z]+\b([^>]*data-i18n=\"[^\"]*\"[^>]*)>\{\{ *'[^}]*>= *2 else")
    missing = []
    for f in TEMPLATES.glob("*.html"):
        for m in pat.finditer(f.read_text(encoding="utf-8")):
            if "data-i18n-agree" not in m.group(1):
                missing.append(f"{f.name}: {m.group(0)[:80]}")
    assert not missing, missing


def test_french_keeps_server_text_over_dictionary_p2_173():
    """P2-173 : en français, le texte du serveur fait foi (le dictionnaire disait « passe » pour « passage »)."""
    texts = _run("fr", [
        {"key": "history.no_runs", "text": "Aucun passage automatique enregistré pour l'instant."},
        {"key": "chess.title", "text": "Texte serveur"},
    ])
    assert texts == ["Aucun passage automatique enregistré pour l'instant.", "Texte serveur"]


def test_switching_back_to_french_restores_server_text_p2_173():
    elems = [
        {"key": "history.no_runs", "text": "Aucun passage automatique enregistré pour l'instant."},
        {"key": "history.runs", "text": "passage enregistré", "attrs": {"data-i18n-agree": ""}},
        {"key": "cle.absente", "text": "Texte serveur"},
    ]
    english = _run("en", elems)
    assert english[0] != elems[0]["text"] and english[1] == "saved runs" and english[2] == "Texte serveur"
    assert _run("en", elems, then="fr") == [e["text"] for e in elems]


def _dictionaries() -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node absent")
    script = r"""
const fs = require('fs'), vm = require('vm'); const out = {fr: {}, en: {}};
for (const f of JSON.parse(process.argv[1])) {
  const src = fs.readFileSync(f, 'utf8'); const m = src.match(/const (D|L|P|T)\s*=\s*\{/); if (!m) continue;
  let i = src.indexOf('{', m.index), d = 0, j = i, q = null;
  for (; j < src.length; j++) { const c = src[j];
    if (q) { if (c === '\\') { j++; continue; } if (c === q) q = null; continue; }
    if (c === "'" || c === '"' || c === '`') { q = c; continue; }
    if (c === '{') d++; else if (c === '}') { d--; if (!d) break; } }
  const o = vm.runInNewContext('(' + src.slice(i, j + 1) + ')');
  Object.assign(out.fr, o.fr || {}); Object.assign(out.en, o.en || {});
}
process.stdout.write(JSON.stringify(out));
"""
    scripts = [str(ROOT / "static" / s) for s in SCRIPTS]
    out = subprocess.run([node, "-e", script, json.dumps(scripts)], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


def test_no_template_renders_english_dictionary_text_p2_173():
    """Le français n'étant plus réappliqué par le navigateur, aucun gabarit ne doit rendre le texte ANGLAIS d'une clé."""
    import html
    import re

    d = _dictionaries()
    assert len(d["fr"]) > 200 and len(d["en"]) > 200
    pat = re.compile(r'data-i18n="([^"{]+)"[^>]*>([^<{]+)<')
    english = []
    for f in TEMPLATES.glob("*.html"):
        for key, text in pat.findall(f.read_text(encoding="utf-8")):
            text = html.unescape(text.strip())
            if text and d["en"].get(key, "").strip() == text and d["fr"].get(key, "").strip() not in ("", text):
                english.append(f"{f.name}: {key} = {text}")
    assert not english, english


def test_placeholders_never_raw_key_and_french_server_text_kept_p2_173():
    elem = {"ph": "registry.placeholder", "placeholder": "Joueuse, club ou équipe nationale"}
    assert _run("fr", [elem]) == ["Joueuse, club ou équipe nationale"]
    assert _run("en", [elem]) == ["Player, club or national team"]
    assert _run("en", [elem], then="fr") == ["Joueuse, club ou équipe nationale"]
    # Clé absente de tous les dictionnaires : jamais la clé brute en placeholder.
    assert _run("en", [{"ph": "cle.absente", "placeholder": "Texte serveur"}]) == ["Texte serveur"]


def test_tactical_chess_playbook_in_french_p2_175():
    import sys

    sys.path.insert(0, str(ROOT))
    from services.tactical_chess import DEFENCE_PLAYBOOK, recommend_counter_plan

    plan = recommend_counter_plan("drop_2_4", {})
    assert plan["label"] == "Repli 2–4 / sur le centre" and plan["confidence_label"] == "Confiance faible"
    assert "arbre de décision" in plan["principle"]
    assert recommend_counter_plan("press", {"a": 1, "b": 1})["confidence_label"] == "Confiance moyenne"
    for p in DEFENCE_PLAYBOOK.values():
        for text in [p["label"], p["defensive_goal"], *p["attack_counters"], *p["defence_reply"]]:
            assert not any(w in f" {text} " for w in (" the ", " and ", " defender ")), text


def test_simulation_statuses_and_disclaimer_in_french_p2_176():
    import sys

    sys.path.insert(0, str(ROOT))
    from services.rating_labels import evidence_label

    assert evidence_label("PROVISIONAL") == "données provisoires"
    assert evidence_label("PARTIAL_CURRENT") == "effectif actuel partiel"
    assert evidence_label("CONFIRMED_HEAVY") == "données confirmées abondantes"
    assert evidence_label("PARTIAL_PUBLIC") == "données publiques partielles"
    assert evidence_label("RESEARCH_REQUIRED") == "recherche nécessaire"
    source = (ROOT / "services" / "simulation.py").read_text(encoding="utf-8")
    assert "ni un modèle de pari" in source and "not a betting model" not in source
    page = (TEMPLATES / "match_simulation.html").read_text(encoding="utf-8")
    assert "evidence_label(result.data_status_a)" in page and "evidence_label(result.roster_status_b)" in page


def test_user_facing_errors_of_import_and_capture_in_french_p2_177():
    """Messages d'erreur renvoyés à l'utilisateur sur le parcours import / capture / codage : plus d'anglais."""
    import re

    files = sorted({p.relative_to(ROOT).as_posix() for p in [*ROOT.glob("*_routes*.py"), ROOT / "main.py",
                    ROOT / "services" / "capture_chunks.py", ROOT / "services" / "live_frame_match_analysis.py",
                    ROOT / "services" / "rapid_match_analysis.py", ROOT / "services" / "mosaic_match_analysis.py"]})
    assert len(files) > 20
    pat = re.compile(r"""(?:HTTPException\(\s*(?:status_code=)?\d+,\s*(?:detail=)?|detail=|RapidAnalysisError\()f?(["'])([A-Z][^"']*)\1""")
    english = []
    for name in files:
        for m in pat.finditer((ROOT / name).read_text(encoding="utf-8")):
            text = m.group(2)
            if re.search(r"\b(the|is|are|not|required|missing|invalid|only|cannot|does|must|exceeds|failed)\b", text):
                english.append(f"{name}: {text}")
    assert not english, english


def test_switching_back_to_french_restores_server_markup():
    """Retour en français : le balisage interne rendu par le serveur (lien, gras) est restauré, pas seulement le texte."""
    elems = [{"key": "history.no_runs", "text": "Aucun passage enregistré, voir l'aide.",
              "html": "Aucun passage enregistré, voir <a href=\"/aide\">l'aide</a>."}]
    assert _run("en", elems, then="fr") == [elems[0]["html"]]
    # Sans balisage : comportement inchangé (texte restauré).
    assert _run("en", [{"key": "history.no_runs", "text": "Texte serveur"}], then="fr") == ["Texte serveur"]


def test_english_section_eyebrows_translated_p3_30():
    """Surtitres de section rendus en anglais côté serveur (P3-30) : traduits en français."""
    banned = ["COACH INTELLIGENCE", "SHOT INTELLIGENCE", "TACTICAL INTELLIGENCE", "MATCH INTELLIGENCE",
              "PLAYER MATCH DATA", "MODEL VALIDATION", "RAPID LONG-VIDEO PIPELINE", "EVIDENCE FIRST",
              "EPHEMERAL GUEST MODE", "PLAYER DATA COVERAGE", "NATIONAL TEAM INTELLIGENCE",
              "EUROPEAN CHAMPIONSHIPS", "ELITE WOMEN", "PREMIUM COACH ANALYSIS", "ANALYSIS LIBRARY",
              "TEAM STATS PUBLIÉES"]
    pages = ["coaches.html", "guest.html", "benchmarks.html", "match_analysis_workspace.html",
             "analysis_library.html", "analysis_library_ultimate_detail.html", "premium_analysis_library.html",
             "premium_analysis_library_detail.html", "premium_national_teams.html", "player_data.html"]
    found = [(p, b) for p in pages for b in banned if b in (TEMPLATES / p).read_text(encoding="utf-8")]
    assert found == []
    guest = (TEMPLATES / "guest.html").read_text(encoding="utf-8")
    assert "Essayer un lien de match" in guest and "Ouvrir la démo" in guest
    bench = (TEMPLATES / "benchmarks.html").read_text(encoding="utf-8")
    assert "Matchs de référence officiels" in bench and "Sources officielles" in bench
