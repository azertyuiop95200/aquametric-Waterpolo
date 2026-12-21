"""P1-354 : double clic sur « Créer mon compte ».

Avant : les envois simultanés passaient tous la vérification « e-mail déjà pris ? » pendant le hachage du mot de
passe ; le second échouait en erreur 500 (IntegrityError, e-mail unique). Requêtes réellement simultanées : plusieurs
``TestClient``.
"""
import os
import threading
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import func, select

import main
from db import SessionLocal
from main import app
from models import User


def _simultaneous(monkeypatch, passwords):
    real_hash = main.hash_password
    barrier = threading.Barrier(len(passwords))

    def slow_hash(pw):   # tous les envois passent la vérification avant que l'un n'enregistre le compte
        barrier.wait(5)
        return real_hash(pw)
    monkeypatch.setattr(main, "hash_password", slow_hash)
    email = f"double-{uuid.uuid4().hex[:10]}@example.com"
    results = {}

    def send(i, pw):
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post("/register", data={"name": "D", "email": email, "password": pw}, follow_redirects=False)
        results[i] = (resp.status_code, client.get("/dashboard", follow_redirects=False).status_code)
    threads = [threading.Thread(target=send, args=(i, pw)) for i, pw in enumerate(passwords)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    db = SessionLocal()
    try:
        count = db.scalar(select(func.count()).select_from(User).where(User.email == email))
    finally:
        db.close()
    return results, count


def test_double_submit_creates_one_account_and_logs_every_tab_in(monkeypatch):
    results, count = _simultaneous(monkeypatch, ["password123", "password123"])
    assert count == 1
    assert sorted(results.values()) == [(303, 200), (303, 200)]   # aucune erreur 500, les deux onglets connectés


def test_simultaneous_signup_with_other_password_is_refused_not_logged_in(monkeypatch):
    results, count = _simultaneous(monkeypatch, ["password123", "autre-mdp-456"])
    assert count == 1
    statuses = sorted(r[0] for r in results.values())
    assert statuses == [303, 400]                                  # jamais connecté au compte d'un autre
    refused = [r for r in results.values() if r[0] == 400][0]
    assert refused[1] != 200
