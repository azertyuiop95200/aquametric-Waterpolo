"""P3-76 : « État des sources » du tableau de bord affichait le fournisseur seul (« World Aquatics » deux fois : calendrier
et classements) et « 0 enregistrements ». Nom de la source (fournisseur en infobulle) et accord en français."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_dashboard_sources_are_distinct_and_french():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p376-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    page = client.get("/dashboard").text
    strip = page[page.index('class="source-strip"'):]
    strip = strip[:strip.index("</section>")]
    names = [chunk.split("</b>")[0].split(">")[-1] for chunk in strip.split("<b ")[1:]]
    assert names and len(names) == len(set(names)), names
    assert "0 enregistrements" not in strip
