"""PR108: SQLite reopen/retry contract, actual route AST, mocked ORM/executor."""
import ast
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

class Persistence(unittest.TestCase):
    def test_restart_retry_only_rejected(self):
        source = Path(__file__).resolve().parents[1] / "source/tracking3d_routes.py"
        node = next(n for n in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(n, ast.FunctionDef) and n.name == "resume_interrupted")
        ns = dict(select=Mock(), Tracking3DJob=Mock(), _ACTIVE=set())
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), ns)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "jobs.db"
            conn = sqlite3.connect(path)
            conn.execute("create table jobs(id integer, status text, message text)")
            conn.executemany("insert into jobs values (?, ?, ?)", [(i,"queued","") for i in range(1,5)])
            conn.commit()
            rows = [NS(id=i,status=s,message=m,params_json="{}") for i,s,m in conn.execute("select * from jobs")]
            db = Mock()
            db.scalars.return_value.all.return_value = rows
            def commit():
                conn.executemany("update jobs set status=?,message=? where id=?", [(r.status,r.message,r.id) for r in rows])
                conn.commit()
            db.commit.side_effect = commit
            def submit(i):
                if i == 2:
                    raise RuntimeError("rejected")
                rows[i-1].status = "done"
                commit()
            ns["_submit_job"] = submit
            try:
                self.assertEqual(ns["resume_interrupted"](db,1), [1,3,4])
            finally:
                conn.close()
            conn = sqlite3.connect(path)
            try:
                pending = conn.execute("select id,message from jobs where status='queued'").fetchall()
                self.assertEqual(len(pending),1)
                self.assertEqual(pending[0][0],2)
                self.assertIn("rejected",pending[0][1])
                rows[:] = [NS(id=i,status="queued",message=m,params_json="{}") for i,m in pending]
                def retry(i):
                    self.assertEqual(i,2)
                    rows[0].status = "done"
                    commit()
                ns["_submit_job"] = Mock(side_effect=retry)
                self.assertEqual(ns["resume_interrupted"](db,1),[2])
                ns["_submit_job"].assert_called_once_with(2)
                self.assertEqual(conn.execute("select count(*) from jobs where status='done'").fetchone()[0],4)
                self.assertEqual(conn.execute("select count(*) from jobs").fetchone()[0],4)
            finally:
                conn.close()
