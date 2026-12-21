"""P1-841 : tentatives de connexion limitées PAR COMPTE, en plus de la limite par adresse IP.

La limite par adresse (``security.py``) lit ``X-Forwarded-For``, que le visiteur peut écrire lui-même, et une connexion
réussie à un autre compte la remet à zéro : le mot de passe d'un compte pouvait être essayé sans fin. Seuls les échecs
comptent ; pendant le blocage, même le bon mot de passe est refusé (sinon la limite ne protégerait rien).
"""
from __future__ import annotations

import os
import threading
import time
from collections import deque

WINDOW_SECONDS = int(os.getenv("AUTH_RATE_WINDOW_SECONDS", "300"))
MAX_FAILURES = int(os.getenv("AUTH_ACCOUNT_MAX_FAILURES", "20"))
MAX_ACCOUNTS = 10_000

_failures: dict[str, deque] = {}
_lock = threading.Lock()


def _key(email: str) -> str:
    return (email or "").strip().lower()[:320]


def _recent(key: str, now: float) -> deque | None:
    queue = _failures.get(key)
    if queue is None:
        return None
    while queue and queue[0] <= now - WINDOW_SECONDS:
        queue.popleft()
    if not queue:
        _failures.pop(key, None)
        return None
    return queue


def wait_seconds(email: str) -> int:
    """Secondes à attendre avant un nouvel essai pour ce compte (0 = essai permis)."""
    now = time.monotonic()
    with _lock:
        queue = _recent(_key(email), now)
        if not queue or len(queue) < MAX_FAILURES:
            return 0
        return max(1, int(queue[0] + WINDOW_SECONDS - now) + 1)


def record_failure(email: str) -> None:
    now = time.monotonic()
    with _lock:
        if len(_failures) >= MAX_ACCOUNTS:  # mémoire bornée : adresses inventées à la chaîne
            for key in list(_failures):
                _recent(key, now)
            while len(_failures) >= MAX_ACCOUNTS:
                _failures.pop(next(iter(_failures)))
        _failures.setdefault(_key(email), deque(maxlen=MAX_FAILURES)).append(now)


def clear(email: str) -> None:
    with _lock:
        _failures.pop(_key(email), None)
