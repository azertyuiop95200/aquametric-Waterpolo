"""P3-99 : modules « v2 » morts retirés, fonctionnalités conservées."""
import importlib.util

from services.quarter_review import quarter_review


def test_v2_modules_are_gone():
    for name in ("analysis_library_routes_v2", "analysis_input_routes_v2"):
        assert importlib.util.find_spec(name) is None, name


def test_quarter_review_kept():
    review = quarter_review([[2, 1], [0, 3], [1, 1], [2, 0]])
    assert review["lead_changes"] >= 1
    assert len(review["quarters"]) == 4 and review["final"] == (5, 5)


def test_library_addresses_still_served():
    """Les adresses de la bibliothèque restent servies (par `premium_product_routes`, qui masquait déjà les
    anciennes routes v2 — vérifié par appel réel, pas seulement par l'ordre de `app.routes`)."""
    import uuid
    from fastapi.testclient import TestClient
    from main import app

    client = TestClient(app)
    email = f"p399-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/register", data={"name": "P399", "email": email, "password": "password123"})
    assert client.get("/analysis-library").status_code == 200
    assert client.get("/analysis-library/999999").status_code == 404


def test_free_team_helpers_live_in_v3():
    import analysis_input_routes_v3 as v3

    assert v3._category("Féminin") == "Women" and v3._category("m") == "Men" and v3._category("") == "Mixed/Other"
    assert callable(v3._free_team)
