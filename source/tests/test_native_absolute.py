import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from local_native_picker import choose_video_paths

class NativeAbsoluteTest(unittest.TestCase):
    def test_mixed_batch_rejected(self):
        window = Mock()
        window.create_file_dialog.return_value = ('/tmp/Q1.mp4', 'Q2.mp4')
        with self.assertRaisesRegex(ValueError, 'sélection native'):
            choose_video_paths(window, SimpleNamespace(OPEN_DIALOG=7))

    def test_valid_batch(self):
        window = Mock()
        window.create_file_dialog.return_value = ('/tmp/Q2.mp4', '/tmp/Q1.mp4', '/tmp/Q2.mp4')
        self.assertEqual(choose_video_paths(window, SimpleNamespace(OPEN_DIALOG=7)), ['/tmp/Q2.mp4', '/tmp/Q1.mp4'])
