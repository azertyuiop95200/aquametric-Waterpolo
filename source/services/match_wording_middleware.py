"""Pages d'un match masculin accordées au masculin (P3-64, suite de P2-213).

L'interface est rédigée au féminin (« la gardienne », « les joueuses », « Rapport joueuse »). Pour un match dont la
catégorie est masculine (codage « hommes », sinon équipe « Men »), les pages HTML ``GET /matches/{id}/…`` passent par
``analytics.wording.masculinize_html`` : texte visible seulement (balises, scripts, styles, noms de colonnes cités
intacts). La navigation latérale (``<aside>…</aside>``), commune à tout le site, n'est pas modifiée.

Middleware ASGI pur, placé SOUS la compression (il voit le HTML en clair). Il ne change ni le statut ni les droits :
la route a déjà vérifié la propriété du match ; seul le corps d'une réponse 200 ``text/html`` est réécrit.
"""
import re

_PATH = re.compile(r"^/matches/(\d+)(?:/|$)")
_ASIDE = re.compile(r"(<aside\b.*?</aside>)", re.S | re.I)


def masculinize_page(html: str) -> str:
    from analytics.wording import masculinize_html

    parts = _ASIDE.split(html)
    return "".join(p if i % 2 else masculinize_html(p) for i, p in enumerate(parts))


_MEN_SCRIPT = '<script src="/static/wording-men.js" defer></script>'
_BODY_END = re.compile(r"</body\s*>", re.I)


def inject_men_script(html: str) -> str:
    """P3-585 : textes écrits ensuite par JavaScript (tableau des actions, messages, prompt / confirm) accordés eux aussi
    (``static/wording-men.js``, même règles que ``analytics.wording``). Inséré avant le dernier ``</body>`` d'une page
    complète ; un fragment HTML (sans ``</body>``) reste tel quel."""
    found = list(_BODY_END.finditer(html))
    if not found or _MEN_SCRIPT in html:
        return html
    at = found[-1].start()
    return html[:at] + _MEN_SCRIPT + html[at:]


def match_is_men(match_id: int) -> bool:
    try:
        from db import SessionLocal
        from models import Match
        from match_stats_routes import _coding, _default_category
    except Exception:  # pragma: no cover - import circulaire au démarrage
        return False
    db = SessionLocal()
    try:
        match = db.get(Match, match_id)
        return bool(match) and _default_category(match, _coding(db, match.id)) == "hommes"
    except Exception:
        return False
    finally:
        db.close()


class MatchWordingMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("method") != "GET":
            return await self.app(scope, receive, send)
        m = _PATH.match(scope.get("path") or "")
        if not m:
            return await self.app(scope, receive, send)

        start = {}
        chunks = []
        state = {"rewrite": False}

        async def wrapped(message):
            if message["type"] == "http.response.start":
                headers = {k.lower(): v for k, v in message.get("headers", [])}
                ctype = headers.get(b"content-type", b"").decode("latin-1")
                if message.get("status") == 200 and ctype.startswith("text/html") \
                        and b"content-encoding" not in headers:
                    state["rewrite"] = True
                    start.update(message)
                    return
                return await send(message)
            if message["type"] == "http.response.body" and state["rewrite"]:
                chunks.append(message.get("body", b""))
                if message.get("more_body"):
                    return
                body = b"".join(chunks)
                try:
                    if match_is_men(int(m.group(1))):
                        body = inject_men_script(masculinize_page(body.decode("utf-8"))).encode("utf-8")
                except Exception:
                    pass  # en cas de doute, la page part telle quelle
                headers = [(k, v) for k, v in start.get("headers", []) if k.lower() != b"content-length"]
                headers.append((b"content-length", str(len(body)).encode("latin-1")))
                await send({**start, "headers": headers})
                return await send({"type": "http.response.body", "body": body, "more_body": False})
            return await send(message)

        return await self.app(scope, receive, wrapped)
