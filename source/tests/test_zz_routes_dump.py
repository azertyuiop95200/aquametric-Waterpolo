import os
import subprocess
import sys

CODE = r'''
from main import app
for i, r in enumerate(app.router.routes):
    p = getattr(r, "path", None)
    ep = getattr(r, "endpoint", None)
    if p in ("/matches", "/analysis/url/create", "/matches/{match_id}/analysis/start", "/matches/{match_id}/analysis/result") or "premium" in str(getattr(ep, "__module__", "")):
        print("ROUTE", i, p, sorted(getattr(r, "methods", None) or []), getattr(ep, "__module__", None), getattr(ep, "__name__", None))
print("TOTAL", len(app.router.routes))
import fastapi
print("FASTAPI", fastapi.__version__)
for i, r in enumerate(app.router.routes[:20]):
    print("HEAD", i, type(r).__module__, type(r).__name__, getattr(r, "path", None), [a for a in dir(r) if not a.startswith("__")][:40])

'''


def test_dump_routes():
    env = dict(os.environ, DATABASE_URL="sqlite:////tmp/dump_routes.db")
    out = subprocess.run([sys.executable, "-c", CODE], capture_output=True, text=True, env=env, cwd=os.path.dirname(os.path.dirname(__file__)))
    print(out.stdout[-6000:])
    print(out.stderr[-3000:])
    import main
    print("SUITE TOTAL", len(main.app.router.routes))
    assert False, "dump"
