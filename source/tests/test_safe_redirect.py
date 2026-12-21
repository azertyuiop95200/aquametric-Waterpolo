"""Retour vers la page demandée après connexion, sans redirection ouverte (P1-165)."""

from services.safe_redirect import login_url_for, safe_next


def test_local_paths_are_kept():
    assert safe_next("/matches/3/statistiques") == "/matches/3/statistiques"
    assert safe_next("/matches/3/analysis/result?tab=video") == "/matches/3/analysis/result?tab=video"


def test_external_or_dangerous_targets_fall_back_to_dashboard():
    for bad in [
        None, "", "   ", "https://evil.example/x", "//evil.example", "/\\evil.example", "\\\\evil",
        "javascript:alert(1)", "dashboard", "/ok\r\nSet-Cookie: x", "/login", "/login?next=/x",
        "/logout", "/register", "/" + "a" * 3000, 42,
    ]:
        assert safe_next(bad) == "/dashboard", bad


def test_login_url_encodes_the_target_and_refuses_unsafe_paths():
    assert login_url_for("/matches/3/statistiques", "a=1&b=2") == "/login?next=%2Fmatches%2F3%2Fstatistiques%3Fa%3D1%26b%3D2"
    assert login_url_for("//evil.example") == "/login"
    assert login_url_for("/login") == "/login"
