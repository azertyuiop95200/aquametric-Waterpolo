import ast
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
class Guard(unittest.TestCase):
    def test_active_and_missing_params_not_resubmitted(self):
        rows=[NS(id=1,params_json='{}'),NS(id=2,params_json=''),NS(id=3,params_json='{}'),NS(id=4,params_json='{}')]
        db=Mock(); db.scalars.return_value.all.return_value=rows
        submit=Mock(side_effect=[RuntimeError('rejected'),None])
        ns=dict(select=Mock(),Tracking3DJob=Mock(),_ACTIVE={1},_submit_job=submit)
        source = Path(__file__).resolve().parents[1] / 'source/tracking3d_routes.py'
        node = next(n for n in ast.parse(source.read_text(encoding='utf-8')).body if isinstance(n, ast.FunctionDef) and n.name == 'resume_interrupted')
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), ns)
        self.assertEqual(ns['resume_interrupted'](db,1),[4])
        self.assertEqual([c.args[0] for c in submit.call_args_list],[3,4])
        self.assertFalse(hasattr(rows[0],'status'))
        self.assertFalse(hasattr(rows[1],'status'))
        self.assertIn('rejected',rows[2].message)
        self.assertEqual(db.commit.call_count,3)
