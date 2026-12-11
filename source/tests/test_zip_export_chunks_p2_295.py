"""P2-295 : le dossier .zip complet partait ligne par ligne (BytesIO itéré par ``StreamingResponse``) — 59 s pour
89 Mio d'extraits. Il part maintenant par blocs de 1 Mio, avec sa taille annoncée, octets identiques."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n1,6:55,B,7,tir,arret\n"


def test_zip_chunks_are_large_blocks_not_lines():
    from analysis_product_routes import zip_chunks
    data = (b"\n" * 7 + b"x") * 400_000  # 3,2 Mo, une « ligne » tous les octets
    buf = io.BytesIO(data)
    buf.seek(len(data))  # position finale après écriture : le générateur repart du début
    chunks = list(zip_chunks(buf))
    assert b"".join(chunks) == data
    assert len(chunks) == 4 and all(len(c) == 1 << 20 for c in chunks[:-1])


def test_export_zip_route_sends_few_body_messages_and_length():
    import anyio
    from fastapi.testclient import TestClient
    from main import app
    import analysis_product_routes as apr

    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2295-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    whole = client.get(f"/matches/{match_id}/analysis/export.zip")
    assert whole.status_code == 200 and int(whole.headers["content-length"]) == len(whole.content)
    zipfile.ZipFile(io.BytesIO(whole.content)).testzip()

    # Même route appelée en ASGI brut : nombre de messages de corps reçus par le serveur.
    cookie = "; ".join(f"{k}={v}" for k, v in client.cookies.items())
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http",
             "path": f"/matches/{match_id}/analysis/export.zip", "raw_path": b"", "query_string": b"",
             "root_path": "", "server": ("testserver", 80), "client": ("127.0.0.1", 1),
             "headers": [(b"host", b"testserver"), (b"cookie", cookie.encode())]}
    bodies = []
    sent = []

    async def receive():
        if not sent:
            sent.append(1)
            return {"type": "http.request", "body": b"", "more_body": False}
        await anyio.sleep_forever()

    async def send(message):
        if message["type"] == "http.response.body":
            bodies.append(message.get("body", b""))

    anyio.run(app, scope, receive, send)
    payload = b"".join(bodies)
    assert payload[:2] == b"PK" and payload.count(b"\n") > 0
    assert len([b for b in bodies if b]) <= len(payload) // apr.ZIP_CHUNK + 1
