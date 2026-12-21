"""P3-423 : champs de formulaire sans nom accessible (lecteur d'écran : « zone de texte » sans plus).

Avant : page de codage (/codage) — 9 champs (vidéo locale, liens YouTube, période, temps restant, noms des équipes,
catégorie, fichiers de stats, mode d'import) ; /simulation (2 champs « joueuse absente ») ; /player-intelligence
(recherche). Ce test parcourt TOUTES les pages HTML GET (sans paramètre ou avec l'identifiant du match) et exige pour
chaque champ visible un <label>, un aria-label / aria-labelledby ou un title ; <html lang="fr"> ; alt sur chaque image."""
import os
import re
import uuid
from html.parser import HTMLParser

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from starlette.routing import Route

from main import app


class _Form(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lang, self.labels_for, self.in_label, self.fields, self.imgs = None, set(), 0, [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.lang = a.get("lang")
        elif tag == "label":
            self.in_label += 1
            if a.get("for"):
                self.labels_for.add(a["for"])
        elif tag == "img":
            self.imgs.append(a)
        elif tag in ("input", "select", "textarea"):
            if a.get("type", "text") in ("hidden", "submit", "button", "image", "reset"):
                return
            named = bool(a.get("aria-label") or a.get("aria-labelledby") or a.get("title")) or self.in_label > 0
            self.fields.append((tag, a.get("id"), a.get("name"), named))

    def handle_endtag(self, tag):
        if tag == "label":
            self.in_label = max(0, self.in_label - 1)

    def problems(self):
        bad = [f"{t} id={i} name={n}" for t, i, n, named in self.fields if not named and not (i and i in self.labels_for)]
        bad += [f"img {a.get('src')} sans alt" for a in self.imgs if "alt" not in a]
        return bad


def _served_routes(routes):
    """Routes finales, en descendant dans les routeurs inclus (FastAPI récent : `_IncludedRouter.original_router`)."""
    for route in routes:
        inner = getattr(route, "original_router", None)
        if inner is not None:
            yield from _served_routes(inner.routes)
            continue
        yield route


def test_every_html_page_names_its_form_fields():
    client = TestClient(app)
    client.post("/register", data={"name": "L", "email": f"p3423-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n1,4:00,B,9,tir,arret\n"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Adv"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    failures, checked, seen = {}, 0, set()
    for route in _served_routes(app.router.routes):
        if not isinstance(route, Route) or "GET" not in (route.methods or ()):
            continue
        if re.search(r"\{(?!match_id\})", route.path) or "logout" in route.path or route.path.startswith("/docs"):
            continue
        path = route.path.replace("{match_id}", str(mid))
        if path in seen:
            continue
        seen.add(path)
        resp = client.get(path)
        if resp.status_code != 200 or "text/html" not in resp.headers.get("content-type", ""):
            continue
        page = _Form()
        page.feed(resp.text)
        checked += 1
        bad = page.problems()
        if page.lang is not None and page.lang != "fr":
            bad.append(f"lang={page.lang}")
        if bad:
            failures[path] = bad
    assert checked >= 20, checked
    assert not failures, "\n".join(f"{k}: {v}" for k, v in failures.items())
    for path in (f"/matches/{mid}/codage", "/simulation", "/player-intelligence", "/login", "/matches/new"):
        assert path in seen


def test_report_charts_are_named_for_screen_readers():
    """Graphiques SVG du rapport statistique (évolution du score, occupation, réseau de passes) : role="img" + aria-label."""
    from analytics.report import heatmap_svg, score_timeline_svg  # noqa: F401  (fonctions publiques touchées)
    client = TestClient(app)
    client.post("/register", data={"name": "S", "email": f"p3423s-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    rows = ["periode,chrono,equipe,joueur,type,issue"]
    for i in range(24):
        rows.append(f"{1 + i % 4},{7 - i % 7}:{10 + i}," + ("A" if i % 3 else "B") + f",{2 + i % 11},tir,"
                    + ("but", "arret", "hors cadre")[i % 3])
    r = client.post("/stats/import/new", files=[("files", ("m.csv", "\n".join(rows).encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Adv"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    page = client.get(f"/matches/{mid}/statistiques").text
    svgs = re.findall(r"<svg[^>]*>", page)
    assert svgs and "Évolution du score au fil du match" in page
    unnamed = [s for s in svgs if "aria-label" not in s and "aria-hidden" not in s]
    assert not unnamed, unnamed
    coding = client.get(f"/matches/{mid}/codage").text
    assert 'aria-label="Bassin : cliquer pour placer l&#39;action"' in coding or "aria-label=\"Bassin : cliquer pour placer l'action\"" in coding
