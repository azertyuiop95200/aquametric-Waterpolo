"""Synthetic route contract; no decoder, DB or native OS required."""
import ast
import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[1] / "source/tracking3d_routes.py"

class DurationContract(unittest.TestCase):
    def test_duration(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "tracking_start")
        node.decorator_list = []
        for local, demo, start, end, duration, expected in [
            (None, False, 0, None, 1800, 1800),
            ("1", False, 0, None, 901, 901),
            ("1", False, 0, None, 1800, 1800),
            ("1", False, 0, None, 3600, 3600),
            ("1", False, 100, 5000, 1800, 1800),
            ("1", False, 100, 400, 1800, 400),
            ("0", False, 100, None, 1800, 1000),
            ("1", True, 0, None, 1800, 90),
            ("0", True, 0, None, 1800, 90),
        ]:
            with self.subTest(local=local, demo=demo, start=start, end=end, duration=duration):
                job = NS(id=1, mode="tracking", status="new", duration_s=duration, team_a_name="A", team_b_name="B")
                payload = NS(start_s=start, end_s=end, team_a_color="blanc", team_b_color="bleu", ball_color="jaune", team_a_name="A", team_b_name="B", model_dump=lambda: {})
                submit, db = Mock(), Mock()
                ns = dict(StartPayload=object, Request=object, Session=object, Depends=lambda x:x, get_db=None, _user=lambda *a:None, _job=lambda *a:job, _ACTIVE=set(), CAP_COLORS={"blanc","bleu"}, BALL_COLORS={"jaune"}, MAX_SEGMENT_S=90 if demo else 900, WEB_DEMO_MODE=demo, os=os, json=json, _clean_name=lambda a,b:a, _submit_job=submit)
                exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"), ns)
                with patch.dict(os.environ, {} if local is None else {"AQUAMETRIC_LOCAL":local}):
                    if local is None:
                        os.environ.pop("AQUAMETRIC_LOCAL", None)
                    result = ns["tracking_start"](1, payload, None, db)
                self.assertEqual(result["end_s"], expected)
                self.assertEqual(json.loads(job.params_json)["end_s"], expected)
                submit.assert_called_once_with(1)
                db.commit.assert_called_once()

if __name__ == "__main__":
    unittest.main()
