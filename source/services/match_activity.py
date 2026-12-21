"""P2-345 : travaux en cours sur un match dans ce processus (fin de capture navigateur et ses tâches de fond).

La suppression d'un match (P2-339) refusait déjà une analyse vidéo ou un suivi en cours, mais pas la fin d'une
capture navigateur : ``/browser-capture/finish`` publie le rapport dans la requête puis met en file la vérification,
les actions IA et l'enrichissement, qui écrivent dans les lignes du match pendant plusieurs minutes. Supprimé entre
temps, le match laissait des lignes orphelines — et en SQLite (déploiement Render), l'identifiant du dernier match
supprimé est réattribué au match suivant, qui aurait hérité de ces lignes.

- ``hold`` / ``release`` : un travail commence / se termine sur un match ; ``hold`` renvoie ``None`` si le match est
  en cours de suppression (l'appelant répond alors 404, comme pour un match absent).
- ``tracked`` : enveloppe une tâche de fond ; le travail est compté dès sa mise en file (pas de trou entre la fin de
  la requête et le début de la tâche).
- ``deleting`` : vérifie « aucun travail en cours » et bloque tout nouveau ``hold`` pendant la suppression, d'un seul
  tenant (pas de course entre la vérification et le début d'un nouveau travail).

Un travail jamais terminé (tâche de fond perdue) cesse de bloquer après ``MAX_AGE_S``.
"""
from __future__ import annotations

import itertools
import threading
import time
from contextlib import contextmanager

MAX_AGE_S = 2 * 3600

_LOCK = threading.Lock()
_ACTIVE: dict[int, dict[int, float]] = {}
_DELETING: set[int] = set()
_COUNTER = itertools.count(1)


def hold(match_id) -> int | None:
    mid = int(match_id)
    with _LOCK:
        if mid in _DELETING:
            return None
        token = next(_COUNTER)
        _ACTIVE.setdefault(mid, {})[token] = time.time()
        return token


def release(match_id, token) -> None:
    if token is None:
        return
    mid = int(match_id)
    with _LOCK:
        works = _ACTIVE.get(mid)
        if works is not None:
            works.pop(token, None)
            if not works:
                _ACTIVE.pop(mid, None)


def _busy_locked(mid: int, now: float) -> bool:
    works = _ACTIVE.get(mid) or {}
    for token, started in list(works.items()):
        if now - started >= MAX_AGE_S:
            works.pop(token, None)
    if not works:
        _ACTIVE.pop(mid, None)
    return bool(works)


def busy(match_id) -> bool:
    with _LOCK:
        return _busy_locked(int(match_id), time.time())


def tracked(match_id, fn):
    """Tâche de fond comptée comme travail en cours sur ``match_id`` jusqu'à sa fin (succès ou erreur)."""
    token = hold(match_id)

    def run(*args, **kwargs):
        if token is None:  # match en cours de suppression au moment de la mise en file : rien à écrire
            return None
        try:
            return fn(*args, **kwargs)
        finally:
            release(match_id, token)

    run.__name__ = getattr(fn, "__name__", "tracked")
    run.__wrapped__ = fn
    return run


@contextmanager
def deleting(match_id):
    """``with deleting(id) as free:`` — ``free`` est False si un travail est en cours (ne rien supprimer) ; sinon,
    aucun nouveau travail ne peut commencer sur ce match avant la sortie du bloc."""
    mid = int(match_id)
    with _LOCK:
        free = not _busy_locked(mid, time.time())
        if free:
            _DELETING.add(mid)
    try:
        yield free
    finally:
        if free:
            with _LOCK:
                _DELETING.discard(mid)
