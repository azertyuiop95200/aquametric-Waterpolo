"""Résolution « par appel réel » de la route qui sert une adresse (P3-101).

L'ordre de `app.routes` ne montre pas les routeurs inclus (`_IncludedRouter` de FastAPI ≥ 0.16x), qui sont
pourtant essayés à leur place : un test qui lit `app.routes[0]` peut affirmer qu'une route sert une adresse alors
qu'une route incluse plus tôt la masque. Ce module rejoue l'algorithme de Starlette (première correspondance
complète, dans l'ordre réel de `app.router.routes`, en descendant dans les routeurs inclus et montés)."""
from starlette.routing import Match


def _scope(method: str, path: str) -> dict:
    return {"type": "http", "method": method.upper(), "path": path, "root_path": "", "headers": [],
            "query_string": b"", "path_params": {}}


def _resolve(routes, scope):
    for route in routes:
        match, _child = route.matches(dict(scope))
        if match != Match.FULL:
            continue
        inner = getattr(route, "original_router", None)
        if inner is not None:                       # _IncludedRouter : descendre dans le routeur d'origine
            found = _resolve(inner.routes, scope)
            if found is not None:
                return found
            continue
        return route
    return None


def served_route(app, method: str, path: str):
    """Route qui sert réellement `method path` (adresse concrète, ex. `/matches/1/analysis/result`), ou None."""
    return _resolve(app.router.routes, _scope(method, path))


def served_module(app, method: str, path: str) -> str | None:
    route = served_route(app, method, path)
    endpoint = getattr(route, "endpoint", None)
    return getattr(endpoint, "__module__", None)
