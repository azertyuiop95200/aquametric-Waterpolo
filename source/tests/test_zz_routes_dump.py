import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_dump_routes():
    import sys
    from main import app
    import main
    print("MAIN FILE", main.__file__, id(app))
    for i, r in enumerate(app.router.routes):
        p = getattr(r, "path", None)
        if p in ("/matches", "/analysis/url/create", "/matches/{match_id}/analysis/start"):
            ep = getattr(r, "endpoint", None)
            print("ROUTE", i, p, sorted(getattr(r, "methods", None) or []), getattr(ep, "__module__", None), getattr(ep, "__name__", None))
    print("TOTAL", len(app.router.routes))
    assert False, "dump"
