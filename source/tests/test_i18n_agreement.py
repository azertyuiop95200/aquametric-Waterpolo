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
SCRIPTS = ["i18n.js", "i18n-v122.js", "i18n-v122-locales.js", "i18n-v123.js"]

HARNESS = r"""
const fs = require('fs'); const vm = require('vm');
const [lang, scriptsJson, elemsJson] = process.argv.slice(1);
const elems = JSON.parse(elemsJson).map(e => ({
  dataset: {i18n: e.key}, textContent: e.text, _attrs: e.attrs || {},
  hasAttribute(n){ return n in this._attrs; }, classList: {toggle(){}},
}));
const queued = [];
const store = {'aquametric.language': lang};
const documentStub = {
  documentElement: {lang},
  querySelectorAll(sel){ return sel === '[data-i18n]' ? elems : []; },
  getElementById(){ return null; },
  addEventListener(){}, readyState: 'complete',
};
const ctx = {document: documentStub, localStorage: {getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = v; }},
  CustomEvent: function(){}, MutationObserver: function(){ return {observe(){}}; }, setTimeout: fn => { queued.push(fn); return 0; }, console};
ctx.window = ctx; ctx.window.addEventListener = () => {}; ctx.window.dispatchEvent = () => {};
vm.createContext(ctx);
for (const f of JSON.parse(scriptsJson)) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx, {filename: f});
for (const fn of queued) fn();
process.stdout.write(JSON.stringify(elems.map(e => e.textContent)));
"""


def _run(lang: str, elems: list[dict]) -> list[str]:
    node = shutil.which("node")
    if not node:
        pytest.skip("node absent")
    scripts = [str(ROOT / "static" / s) for s in SCRIPTS]
    out = subprocess.run(
        [node, "-e", HARNESS, lang, json.dumps(scripts), json.dumps(elems)],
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
