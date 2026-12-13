"""Verrou d'écriture par match (P1-355), pour les routes synchrones « lire puis insérer une ligne unique par match ».

FastAPI exécute les routes ``def`` dans un pool de fils : deux envois simultanés du même formulaire (double clic,
nouvel envoi après coupure réseau) lisaient tous deux « pas encore de ligne » puis l'inséraient → IntegrityError
(contrainte ``match_id`` unique) = erreur 500. Verrous rayés (nombre fixe : mémoire bornée, aucun ménage) ; valable
pour un processus (un seul worker sur Render), la contrainte en base reste le dernier rempart.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager

_STRIPES = [threading.Lock() for _ in range(64)]


@contextmanager
def match_write_lock(kind: str, match_id: int, db=None):
    """Sérialise les écritures ``kind`` d'un même match ; ``db`` fourni = cache de session vidé (relecture fraîche)."""
    lock = _STRIPES[hash((kind, int(match_id))) % len(_STRIPES)]
    with lock:
        if db is not None:
            db.expire_all()
        yield
