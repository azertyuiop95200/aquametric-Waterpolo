"""Retour vers la page demandée après connexion, sans redirection ouverte.

Seuls les chemins locaux sont acceptés (« /matches/3/statistiques?x=1 ») :
une adresse absolue, « //hote », « /\\hote », un schéma (« javascript: »),
des caractères de contrôle ou les pages d'authentification elles-mêmes
renvoient la page par défaut.
"""

from urllib.parse import quote, urlsplit

DEFAULT_AFTER_LOGIN = "/dashboard"
_AUTH_PAGES = {"/login", "/register", "/logout", "/demo-login"}


def safe_next(value, default: str = DEFAULT_AFTER_LOGIN) -> str:
    if not isinstance(value, str):
        return default
    value = value.strip()
    if not value or len(value) > 2000 or not value.startswith("/"):
        return default
    if value.startswith("//") or "\\" in value:
        return default
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return default
    try:
        parts = urlsplit(value)
    except ValueError:
        return default
    if parts.scheme or parts.netloc:
        return default
    if parts.path in _AUTH_PAGES:
        return default
    return value


def login_url_for(path: str, query: str = "") -> str:
    """Adresse de connexion qui ramènera ensuite à ``path`` (+ ``query``)."""
    target = path or "/"
    if query:
        target = f"{target}?{query}"
    target = safe_next(target, default="")
    if not target:
        return "/login"
    return "/login?next=" + quote(target, safe="")
