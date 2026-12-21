"""Erreurs lisibles pour les formulaires envoyés par un navigateur (P2-252).

Un formulaire HTML (import vidéo en double, format refusé, lien invalide…) recevait la réponse
JSON brute ``{"detail": "..."}`` : l'utilisateur voyait du code au lieu d'un message et d'un
retour au formulaire. Seules les navigations de page (``Sec-Fetch-Mode: navigate``, ou à défaut
un ``Accept`` qui demande du HTML) reçoivent une page d'erreur ; les appels ``fetch`` / API et
les clients de test gardent la réponse JSON inchangée.
"""
from __future__ import annotations

from urllib.parse import urlsplit

from services.safe_redirect import safe_next


def wants_html_page(request) -> bool:
    path = request.url.path or ""
    if path.startswith("/api/") or path.endswith((".json", ".csv", ".zip")):
        return False
    mode = (request.headers.get("sec-fetch-mode") or "").lower()
    if mode:
        return mode == "navigate"
    accept = (request.headers.get("accept") or "").lower()
    return "text/html" in accept


def readable_detail(detail, status_code: int) -> str:
    generic = {"not found", "method not allowed", "forbidden", "bad request", "unauthorized"}
    if isinstance(detail, str) and detail.strip() and detail.strip().lower() not in generic:
        return detail.strip()
    if isinstance(detail, list):  # erreurs de validation FastAPI
        fields = []
        for item in detail:
            loc = item.get("loc") if isinstance(item, dict) else None
            if loc:
                fields.append(str(loc[-1]))
        if fields:
            return "Champ manquant ou invalide : " + ", ".join(dict.fromkeys(fields)) + "."
    if status_code == 404:
        return "Page ou match introuvable (supprimé, ou appartenant à un autre compte)."
    if status_code == 405:
        return "Cette adresse ne s’ouvre pas directement : passe par le formulaire ou la page du match."
    if status_code == 403:
        return "Action non autorisée pour ce compte."
    if status_code == 413:
        return "Fichier trop volumineux."
    return "La demande n’a pas pu être traitée."


def back_url(request) -> str:
    """Page d'où vient le formulaire (même site uniquement), sinon la page « Nouvelle analyse »."""
    referer = request.headers.get("referer") or ""
    try:
        parts = urlsplit(referer)
    except ValueError:
        return "/matches/new"
    if parts.netloc and parts.netloc != request.url.netloc:
        return "/matches/new"
    local = parts.path + (f"?{parts.query}" if parts.query else "")
    target = safe_next(local, default="/matches/new")
    if target == request.url.path and request.method == "GET":
        return "/matches"
    return target
