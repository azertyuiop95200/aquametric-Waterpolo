"""Réglages communs des tests : les passes spécialisées R25 (passes de balle, lecture ciblée des
bonnets) multiplient le nombre de séquences d'un plan. Les tests historiques comptent les
séquences de la passe principale ; ces passes y sont donc coupées par défaut. Les tests R25 les
activent explicitement."""
import pytest


@pytest.fixture(autouse=True)
def _r25_specialist_passes_off_by_default(monkeypatch, request):
    if request.node.get_closest_marker("specialist_passes"):
        return
    monkeypatch.setenv("AQUAMETRIC_PASSING_PASS", "0")
    monkeypatch.setenv("AQUAMETRIC_FOCUS_PASS", "0")


def pytest_configure(config):
    config.addinivalue_line("markers", "specialist_passes: active les passes spécialisées R25")
