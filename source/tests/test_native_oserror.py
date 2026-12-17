import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from local_native_picker import choose_video_paths

class NativeOSErrorTest(unittest.TestCase):
    def test_oserror_then_retry(self):
        paths = [str(Path.cwd() / name) for name in ('Q2.mp4', 'Q1.mp4')]
        window = Mock()
        window.create_file_dialog.side_effect = [OSError('backend unavailable'), tuple(paths)]
        api = SimpleNamespace(OPEN_DIALOG=7)
        with self.assertRaisesRegex(ValueError, 'glisser-déposer') as caught:
            choose_video_paths(window, api)
        self.assertIsInstance(caught.exception.__cause__, OSError)
        self.assertEqual(choose_video_paths(window, api), paths)
