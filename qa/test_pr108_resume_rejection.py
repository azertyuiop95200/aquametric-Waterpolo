"""PR108 restart recovery, actual source AST; mocked DB and executor."""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

class ResumeRecovery(unittest.TestCase):
    def test_rejected_second_segment_does_not_block_others(self):
        source = Path(__file__).resolve().parents[1] / "source/tracking3d_routes.py"
        node = next(n for n in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(n, ast.FunctionDef) and n.name == "resume_interrupted")
        rows = [NS(id=i, params_json="{}") for i in range(1, 5)]
        db = Mock()
        db.scalars.return_value.all.return_value = rows
        submit = Mock(side_effect=[None, RuntimeError("rejected"), None, None])
        ns = dict(select=Mock(), Tracking3DJob=Mock(), _ACTIVE=set(), _submit_job=submit)
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), ns)
        self.assertEqual(ns["resume_interrupted"](db, 1), [1, 3, 4])
        self.assertEqual(submit.call_count, 4)
        self.assertEqual(rows[1].status, "queued")
        self.assertIn("rejected", rows[1].message)
        self.assertEqual(db.commit.call_count, 5)
