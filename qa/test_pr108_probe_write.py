"""PR108 regression: actual source AST, mocked OpenCV; no native OS proof."""
import ast
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

class ProbeWrite(unittest.TestCase):
    def test_failed_reference_write(self):
        import cv2
        source = Path(__file__).resolve().parents[1] / "source/local_start_routes.py"
        node = next(n for n in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(n, ast.FunctionDef) and n.name == "_probe")
        ns = {"Path": Path}
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), ns)
        cap = Mock()
        cap.isOpened.return_value = True
        cap.get.return_value = 25
        cap.read.return_value = (True, object())
        with tempfile.TemporaryDirectory() as tmp, patch.object(cv2, "VideoCapture", return_value=cap), patch.object(cv2, "imwrite", return_value=False):
            with self.assertRaises((ValueError, OSError)):
                ns["_probe"](Path(tmp)/"video.avi", Path(tmp))
        cap.release.assert_called_once()

if __name__ == "__main__":
    unittest.main()
