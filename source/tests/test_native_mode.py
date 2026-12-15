import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from local_native_picker import choose_video_paths

class NativeModeTest(unittest.TestCase):
    def test_missing_mode_then_retry(self):
        window = Mock()
        for api in (SimpleNamespace(), SimpleNamespace(FileDialog=SimpleNamespace())):
            with self.subTest(api=api), self.assertRaisesRegex(ValueError, 'glisser-déposer'):
                choose_video_paths(window, api)
        window.create_file_dialog.assert_not_called()
        window.create_file_dialog.return_value = ('/tmp/Q1.mp4', '/tmp/Q2.mp4')
        self.assertEqual(choose_video_paths(window, SimpleNamespace(OPEN_DIALOG=7)), ['/tmp/Q1.mp4', '/tmp/Q2.mp4'])
