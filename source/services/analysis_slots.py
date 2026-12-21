"""P1-845 : nombre d'analyses vidéo lourdes menées EN MÊME TEMPS par ce serveur.

Rien ne le limitait : deux matchs importés à quelques minutes d'écart (même compte ou non) étaient analysés ensemble,
chacun avec sa mémoire (~350 Mo en 1080p). Sur l'hébergement gratuit (512 Mo), le serveur était tué et TOUTES les
analyses en cours perdues. Les suivantes attendent maintenant leur tour, dans l'ordre d'arrivée, et la page le dit.

- petit serveur : une à la fois (analyse d'un fichier, suivi vidéo et Tracking 3D confondus) ;
- ailleurs : la moitié des cœurs, au moins deux ; ``AQUAMETRIC_MAX_ANALYSES`` force le nombre.
Réentrant par fil : l'assemblage des parties lance l'analyse dans le même fil sans s'attendre lui-même.
"""
from __future__ import annotations

import os
import threading
from contextlib import contextmanager

HEARTBEAT_S = 30.0

_COND = threading.Condition()
_WAITING: list[object] = []
_running = 0
_local = threading.local()


def max_analyses() -> int:
    forced = os.getenv("AQUAMETRIC_MAX_ANALYSES", "").strip()
    if forced.isdigit() and int(forced) > 0:
        return int(forced)
    from services.media import small_server
    return 1 if small_server() else max(2, (os.cpu_count() or 2) // 2)


def waiting_message(ahead: int) -> str:
    """« En attente : 1 analyse en cours ou en attente avant celle-ci. »"""
    from services.accords import nb
    return (f"En attente : {nb(ahead, 'autre analyse passe', 'autres analyses passent')} avant celle-ci sur ce serveur. "
            "Elle démarrera seule, tu peux fermer la page.")


@contextmanager
def analysis_slot(on_wait=None):
    """Attend une place (premier arrivé, premier servi) ; ``on_wait(n)`` : n analyses avant celle-ci, à chaque
    changement et au moins toutes les 30 s (une attente longue ne passe pas pour une tâche morte)."""
    global _running
    if getattr(_local, "depth", 0):
        _local.depth += 1
        try:
            yield
        finally:
            _local.depth -= 1
        return
    ticket = object()
    with _COND:
        _WAITING.append(ticket)
    try:
        while True:
            with _COND:
                place = _WAITING.index(ticket)
                if place == 0 and _running < max_analyses():
                    _WAITING.pop(0)
                    _running += 1
                    _COND.notify_all()
                    break
                ahead = place + _running
            if on_wait is not None:  # hors du verrou : écrit en base
                try:
                    on_wait(ahead)
                except Exception as exc:  # l'affichage de l'attente ne fait jamais échouer l'analyse
                    print(f"[analysis-slots] attente non affichée : {type(exc).__name__}: {exc}")
            with _COND:
                if _WAITING.index(ticket) + _running == ahead and not (_WAITING[0] is ticket and _running < max_analyses()):
                    _COND.wait(HEARTBEAT_S)
    except BaseException:
        with _COND:
            if ticket in _WAITING:
                _WAITING.remove(ticket)
                _COND.notify_all()
        raise
    _local.depth = 1
    try:
        yield
    finally:
        _local.depth = 0
        with _COND:
            _running -= 1
            _COND.notify_all()
