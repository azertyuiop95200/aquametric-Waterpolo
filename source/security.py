import os
import time
from collections import defaultdict, deque
from urllib.parse import urlparse

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import PlainTextResponse


# P1-584 : plus grand identifiant qu'une base SQL (SQLite INTEGER, BIGINT) peut contenir. Au-delà, ``db.get`` levait
# OverflowError (« Python int too large to convert to SQLite INTEGER ») -> erreur 500 sur ~40 routes au lieu d'un 404.
MAX_SQL_ID = 2 ** 63 - 1


def oversized_numeric_segment(path: str) -> bool:
    """Vrai si un segment de chemin est un entier (signe facultatif) hors de la plage d'un identifiant SQL.

    Un tel segment ne peut désigner aucune ligne : la ressource n'existe pas (404), jamais une erreur serveur.
    Les fichiers statiques ne sont pas concernés (noms libres)."""
    if path.startswith("/static/"):
        return False
    for seg in path.split("/"):
        digits = seg[1:] if seg[:1] in "+-" else seg
        if len(digits) >= 19 and digits.isascii() and digits.isdigit() and int(digits) > MAX_SQL_ID:
            return True
    return False


def sql_id_in_range(value) -> bool:
    """P1-584 : identifiant reçu d'un formulaire utilisable dans une requête SQL (sinon : « introuvable »)."""
    try:
        return -MAX_SQL_ID <= int(value) <= MAX_SQL_ID
    except (TypeError, ValueError, OverflowError):
        return False


class AquaMetricSecurityMiddleware(BaseHTTPMiddleware):
    """Dependency-light hardening for AquaMetric web deployments.

    Authentication throttling records failed attempts only. Successful logins and
    registrations do not consume the quota, which protects real users and keeps
    automated product tests representative of normal usage.
    """

    AUTH_PATHS = {"/login", "/register", "/demo-login"}

    def __init__(self, app):
        super().__init__(app)
        self.failures = defaultdict(deque)
        self.window_seconds = int(os.getenv("AUTH_RATE_WINDOW_SECONDS", "300"))
        self.max_failures = int(os.getenv("AUTH_RATE_MAX_FAILURES", os.getenv("AUTH_RATE_MAX", "12")))

    def _client_key(self, request: Request):
        host = request.client.host if request.client else "unknown"
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            host = forwarded
        return f"{host}:{request.url.path}"

    def _prune(self, key: str, now: float):
        q = self.failures[key]
        cutoff = now - self.window_seconds
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def _forget_if_empty(self, key: str):
        """P1-841 : une entrée vide par adresse (écrite par le visiteur) n'est pas gardée en mémoire."""
        if not self.failures.get(key):
            self.failures.pop(key, None)

    def _failure_limited(self, request: Request) -> bool:
        if request.url.path not in self.AUTH_PATHS:
            return False
        key = self._client_key(request)
        limited = len(self._prune(key, time.monotonic())) >= self.max_failures
        self._forget_if_empty(key)
        return limited

    def _record_auth_result(self, request: Request, status_code: int):
        if request.url.path not in self.AUTH_PATHS:
            return
        key = self._client_key(request)
        q = self._prune(key, time.monotonic())
        if status_code >= 400:
            q.append(time.monotonic())
        elif status_code < 400:
            q.clear()
        self._forget_if_empty(key)

    @staticmethod
    def _origin_is_valid(request: Request):
        if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return True
        origin = request.headers.get("origin")
        if not origin:
            return True
        try:
            parsed = urlparse(origin)
            origin_host = parsed.netloc.lower()
            request_host = request.headers.get("host", "").lower()
            return bool(origin_host and request_host and origin_host == request_host)
        except Exception:
            return False

    async def dispatch(self, request: Request, call_next):
        if self._failure_limited(request):
            return PlainTextResponse("Trop de tentatives de connexion échouées. Réessaie dans quelques minutes.", status_code=429)
        if not self._origin_is_valid(request):
            return PlainTextResponse("Envoi refusé : la demande vient d’un autre site.", status_code=403)

        if oversized_numeric_segment(request.url.path):
            response = PlainTextResponse("Introuvable.", status_code=404)
        else:
            response = await call_next(request)
        self._record_auth_result(request, response.status_code)

        csp = (
            "default-src 'self'; "
            "base-uri 'self'; form-action 'self'; frame-ancestors 'self'; "
            "object-src 'none'; "
            "script-src 'self' 'unsafe-inline' https://www.youtube.com; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob: https:; media-src 'self' blob: https:; "
            "frame-src 'self' https://www.youtube.com https://www.youtube-nocookie.com; "
            "connect-src 'self' https://www.youtube.com"
        )
        response.headers.setdefault("Content-Security-Policy", csp)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        # Screen/tab capture is intentionally allowed only for AquaMetric's own
        # top-level pages. Camera/microphone access remains disabled; tab audio is
        # part of the display-capture stream and never grants microphone access.
        response.headers.setdefault(
            "Permissions-Policy",
            "display-capture=(self), camera=(), microphone=(), geolocation=(), payment=()",
        )
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        proto = request.headers.get("x-forwarded-proto", request.url.scheme)
        if proto == "https":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.url.path in {"/login", "/register"}:
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def install_security(app):
    # P1-840 : ajouté AVANT (donc exécuté sous) les en-têtes de sécurité et la session.
    from services.upload_guard import UploadGuardMiddleware
    app.add_middleware(UploadGuardMiddleware)
    app.add_middleware(AquaMetricSecurityMiddleware)

    # V12.2 product routes are deliberately registered before rapid/legacy
    # compatibility routers. FastAPI resolves the first matching route, so the
    # premium library, player matrix and evidence-first video sessions must win.
    from rapid_analysis_routes import router as rapid_analysis_router
    from scorer_routes import router as scorer_router
    from premium_ingest_routes import router as premium_ingest_router
    from premium_status_routes import router as premium_status_router
    from resumable_upload_routes import router as resumable_upload_router  # P1-846
    from premium_product_routes import router as premium_product_router, premium_match_brief
    from premium_national_routes import router as premium_national_router
    from player_metrics_routes import router as player_metrics_router
    from video_session_routes import router as video_session_router
    from match_stats_routes import router as match_stats_router  # registers match_stat_codings before create_all
    from tracking_routes import router as tracking_router  # suivi vidéo (P0-10)
    from station_routes import router as station_router  # station d'analyse locale -> site en ligne

    app.include_router(premium_product_router)
    app.include_router(player_metrics_router)
    app.include_router(video_session_router)
    app.include_router(premium_ingest_router)
    app.include_router(resumable_upload_router)
    app.include_router(premium_status_router)
    app.include_router(premium_national_router)
    app.include_router(rapid_analysis_router)
    app.include_router(scorer_router)
    app.include_router(match_stats_router)
    app.include_router(tracking_router)
    app.include_router(station_router)

    # V12.2 invariant: the Executive Coach Brief is a first-class Ultimate
    # analysis endpoint. Keep a direct fallback because historical integration
    # passes can rebuild/copy APIRouters and previously dropped this one route.
    premium_brief_path = "/api/premium/matches/{match_id}/brief"
    premium_brief_present = any(
        getattr(route, "path", None) == premium_brief_path
        and "GET" in (getattr(route, "methods", set()) or set())
        for route in app.routes
    )
    if not premium_brief_present:
        app.add_api_route(
            premium_brief_path,
            premium_match_brief,
            methods=["GET"],
            name="premium_match_brief",
        )
