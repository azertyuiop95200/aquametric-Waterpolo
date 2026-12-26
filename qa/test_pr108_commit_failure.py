"""PR108: synthetic pre-persistence commit failure, actual route AST.
Not native OS validation. An ambiguous commit must not launch analysis or delete potentially persisted videos.
"""
import ast
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

SOURCE = Path(__file__).resolve().parents[1] / "source/local_start_routes.py"

class CommitFailure(unittest.TestCase):
    def test_ambiguous_commit_preserves_staged_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            storage = root / "jobs"
            storage.mkdir()
            paths = [root / f"Q{i}.mp4" for i in range(4)]
            for p in paths:
                p.write_bytes(b"fixture")
            def stage(db, user, p, a, b):
                d = storage / p.stem
                d.mkdir()
                return NS(directory=d)
            db = Mock()
            db.commit.side_effect = RuntimeError("synthetic ambiguous commit failure")
            launch = Mock()
            ns = dict(Path=Path, local_user=Mock(), RedirectResponse=Mock(),
                      VIDEO_EXT={".mp4"}, _import_one=stage, _dir=lambda j:j.directory,
                      shutil=shutil, launch_match=launch, Request=object, Session=object,
                      Form=lambda x:x, Depends=lambda x:x, get_db=None)
            tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
            node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "start_local")
            node.decorator_list = []
            exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"), ns)
            try:
                ns["start_local"](None, list(map(str, paths)), "", "A", "B", db)
            except RuntimeError:
                pass
            launch.assert_not_called()
            self.assertEqual({p.name for p in storage.iterdir()}, {p.stem for p in paths}, "potentially persisted videos must survive")
            db.rollback.assert_called_once()
            self.assertTrue(all(p.read_bytes() == b"fixture" for p in paths))

if __name__ == "__main__":
    unittest.main()
