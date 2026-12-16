import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from local_native_picker import choose_video_paths

class NativeModeFallbackTest(unittest.TestCase):
    def test_partial_modern_api_falls_back_to_legacy(self):
        paths = [str(Path.cwd() / name) for name in ('Q2.mp4', 'Q1.mp4')]
        for dialog in (SimpleNamespace(), SimpleNamespace(OPEN=None)):
            with self.subTest(dialog=dialog):
                window = Mock()
                window.create_file_dialog.return_value = tuple(paths)
                api = SimpleNamespace(FileDialog=dialog, OPEN_DIALOG=7)
                self.assertEqual(choose_video_paths(window, api), paths)
                window.create_file_dialog.assert_called_once()
                self.assertEqual(window.create_file_dialog.call_args.args, (7,))
                self.assertTrue(window.create_file_dialog.call_args.kwargs['allow_multiple'])

    def test_modern_mode_zero_is_not_replaced(self):
        window = Mock()
        window.create_file_dialog.return_value = None
        api = SimpleNamespace(FileDialog=SimpleNamespace(OPEN=0), OPEN_DIALOG=7)
        self.assertEqual(choose_video_paths(window, api), [])
        self.assertEqual(window.create_file_dialog.call_args.args, (0,))
