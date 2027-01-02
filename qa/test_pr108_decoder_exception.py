"""PR108: decoder read exception must release capture; synthetic regression."""
import ast
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

class DecoderException(unittest.TestCase):
    def test_read_exception_releases_capture(self):
        source = Path(__file__).resolve().parents[1] / "source/local_start_routes.py"
        node = next(n for n in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(n, ast.FunctionDef) and n.name == "_probe")
        ns = {"Path": Path}
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), ns)
        cv2 = Mock()
        cap = cv2.VideoCapture.return_value
        cap.isOpened.return_value = True
        cap.get.return_value = 25
        cap.read.side_effect = RuntimeError("decoder failure")
        with patch.dict(sys.modules, {"cv2": cv2}):
            with self.assertRaisesRegex(RuntimeError, "decoder failure"):
                ns["_probe"](Path("fixture.mp4"), Path("."))
        cap.release.assert_called_once()

if __name__ == "__main__":
    unittest.main()
