import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from local_native_picker import choose_video_paths

class NativeDialogFailureTest(unittest.TestCase):
    def test_failure_then_retry(self):
        window = Mock()
        window.create_file_dialog.side_effect = [RuntimeError('backend unavailable'), ('/tmp/Q1.mp4', '/tmp/Q2.mp4')]
        api = SimpleNamespace(OPEN_DIALOG=7)
        with self.assertRaisesRegex(ValueError, 'glisser-déposer'):
            choose_video_paths(window, api)
        self.assertEqual(choose_video_paths(window, api), ['/tmp/Q1.mp4', '/tmp/Q2.mp4'])
