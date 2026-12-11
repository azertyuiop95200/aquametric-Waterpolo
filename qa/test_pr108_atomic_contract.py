"""Independent PR108 contract: execute with python -m unittest discover -s qa -p 'test_pr108*.py'.
AST isolation executes the actual route functions without server, database or video dependencies.
Synthetic probe failure; not a native OS or real video test.
"""
import ast
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import unquote
import uuid
import shutil

SOURCE = Path(__file__).resolve().parents[1] / "source/local_start_routes.py"

class BatchContract(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.rows = []
        self.pending = []
        self.db = SimpleNamespace(add=self.pending.append, commit=self.commit,
                                  rollback=self.pending.clear, flush=lambda: None)
        self.user = SimpleNamespace(id=1)
        self.launch = Mock(return_value=SimpleNamespace(id=42))
        self.bad = set()
        self.ns = dict(Path=Path, uuid=uuid, shutil=shutil, json=json,
                       Request=object, Session=object, Form=lambda x:x,
                       Depends=lambda x:x, get_db=None,
                       local_user=lambda *a:self.user, VIDEO_EXT={".mp4"},
                       RedirectResponse=lambda url,status_code:SimpleNamespace(url=url,status_code=status_code),
                       Tracking3DJob=lambda **kw:SimpleNamespace(**kw),
                       _dir=lambda job:self.root/job.token,
                       _place_video=self.place, _probe=self.probe, launch_match=self.launch)
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        nodes = [n for n in tree.body if isinstance(n,ast.FunctionDef)
                 and n.name in {"_import_one","start_local"}]
        for n in nodes:
            n.decorator_list=[]
        exec(compile(ast.Module(body=nodes,type_ignores=[]),str(SOURCE),"exec"),self.ns)

    def commit(self):
        self.rows.extend(self.pending)
        self.pending.clear()

    def place(self, src, dest):
        dest.mkdir()
        return src

    def probe(self, src, dest):
        if src.name in self.bad:
            raise ValueError("synthetic unreadable video")
        return {"duration_s": 1800.0}

    def run_batch(self, count):
        paths=[]
        for i in range(count):
            p=self.root/f"Q{i+1}.mp4"
            p.touch()
            paths.append(str(p))
        return self.ns["start_local"](None, paths, "", "Équipe A", "Équipe B", self.db)

    def test_single_and_four(self):
        for count in (1,4):
            with self.subTest(count=count):
                self.rows.clear()
                response=self.run_batch(count)
                self.assertEqual(response.status_code,303)
                self.assertNotIn("calibrat",response.url)
                self.assertEqual(len(self.rows),count)
                jobs=self.launch.call_args.args[2]
                self.assertEqual(len(jobs),count)
                self.assertTrue(all(j.duration_s==1800 for j in jobs))

    def test_unreadable_then_retry_is_atomic(self):
        self.bad.add("Q2.mp4")
        response=self.run_batch(4)
        self.assertIn("Lecture impossible",unquote(response.url))
        self.launch.assert_not_called()
        self.assertEqual(len(self.rows),0,"partial committed imports survive failed batch")
        self.bad.clear()
        self.run_batch(4)
        self.assertEqual(len(self.rows),4)

if __name__ == "__main__":
    unittest.main()
