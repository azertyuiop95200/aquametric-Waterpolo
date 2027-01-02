"""Independent PR108 regression; run from repository root with OpenCV installed."""
import ast
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

def load_probe():
    source = Path(__file__).resolve().parents[1] / "source/local_start_routes.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_probe")
    ns = {"Path": Path}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), ns)
    return ns["_probe"]

class ProbeReleaseRegression(unittest.TestCase):
    def test_unreadable_capture_released(self):
        import cv2
        cap = Mock()
        cap.isOpened.return_value = False
        with tempfile.TemporaryDirectory() as tmp, patch.object(cv2, "VideoCapture", return_value=cap):
            with self.assertRaises(ValueError):
                load_probe()(Path(tmp)/"bad.avi", Path(tmp))
            cap.release.assert_called_once()

if __name__ == "__main__":
    unittest.main()
