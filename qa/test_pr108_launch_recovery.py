"""PR108: characterize partial launch failure, using actual route AST.
Strict regression documents unresolved recovery contract; no native OS proof.
"""
import ast
import json
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

class LaunchRecovery(unittest.TestCase):
    def test_match_is_recoverable_after_second_launch_fails(self):
        source = Path(__file__).resolve().parents[1] / "source/local_start_routes.py"
        node = next(n for n in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(n, ast.FunctionDef) and n.name == "launch_match")
        node.decorator_list = []
        rows = []
        start = Mock(side_effect=[None, RuntimeError("synthetic launch failure"), None, None])
        ns = dict(Request=object, json=json, _schema=lambda db: None,
                  _auto_settings=lambda *a: dict(a="A", b="B", team_a_color="blanc",
                      team_b_color="bleu", ball_color="jaune"),
                  tracking=NS(tracking_start=start, StartPayload=lambda **kw: NS(**kw)),
                  LocalMatch=lambda **kw: NS(**kw))
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), ns)
        jobs = [NS(id=i, title="Q") for i in range(1,5)]
        db = NS(add=rows.append, commit=Mock())
        try:
            ns["launch_match"](db, NS(id=1), jobs, "A", "B", None)
        except RuntimeError:
            pass
        self.assertEqual(len(rows), 1)
        self.assertEqual(json.loads(rows[0].job_ids_json), [1, 2, 3, 4])
        db.commit.assert_called_once()
        self.assertEqual(start.call_count, 4, "remaining segments must be attempted after failure")

if __name__ == "__main__":
    unittest.main()
