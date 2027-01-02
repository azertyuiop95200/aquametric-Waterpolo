"""Independent regression: actual source AST, synthetic executor rejection."""
import ast
import unittest
from pathlib import Path
from unittest.mock import Mock

class ExecutorRejection(unittest.TestCase):
    def test_rejected_then_retry(self):
        source = Path(__file__).resolve().parents[1] / "source/tracking3d_routes.py"
        node = next(n for n in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(n, ast.FunctionDef) and n.name == "_submit_job")
        active = set()
        executor = Mock()
        executor.submit.side_effect = [RuntimeError("rejected"), None]
        ns = dict(_ACTIVE=active, RUN_SYNC=False, EXECUTOR=executor, _run_job=Mock())
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), ns)
        with self.assertRaises(RuntimeError):
            ns["_submit_job"](1)
        self.assertNotIn(1, active)
        ns["_submit_job"](1)
        self.assertIn(1, active)
        self.assertEqual(executor.submit.call_count, 2)

if __name__ == "__main__":
    unittest.main()
