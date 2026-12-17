import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from local_native_picker import choose_video_paths, dropped_video_paths

class NativeNulTest(unittest.TestCase):
    def test_picker(self):
        w = Mock()
        w.create_file_dialog.return_value = ('/tmp/Q1.mp4', '/tmp/Q2\x00.mp4')
        with self.assertRaisesRegex(ValueError, 'sélection native'):
            choose_video_paths(w, SimpleNamespace(OPEN_DIALOG=7))
        w.create_file_dialog.return_value = ('/tmp/Q1.mp4', '/tmp/Q2.mp4')
        self.assertEqual(choose_video_paths(w, SimpleNamespace(OPEN_DIALOG=7)), ['/tmp/Q1.mp4', '/tmp/Q2.mp4'])

    def test_drop(self):
        def event(paths):
            return {'dataTransfer': {'files': [{'pywebviewFullPath': p} for p in paths]}}
        with self.assertRaisesRegex(ValueError, 'sélection native'):
            dropped_video_paths(event(['/tmp/Q1.mp4', '/tmp/Q2\x00.mp4']))
        self.assertEqual(dropped_video_paths(event(['/tmp/Q1.mp4', '/tmp/Q2.mp4'])), ['/tmp/Q1.mp4', '/tmp/Q2.mp4'])
