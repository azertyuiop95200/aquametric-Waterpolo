import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from local_native_picker import choose_video_paths

class NativePickerTest(unittest.TestCase):
    def test_multiple_confirmed_paths(self):
        window = Mock()
        window.create_file_dialog.return_value = ('/tmp/Q1.mp4', '/tmp/Q2.mp4')
        self.assertEqual(choose_video_paths(window, SimpleNamespace(FileDialog=SimpleNamespace(OPEN=1))), ['/tmp/Q1.mp4', '/tmp/Q2.mp4'])
        self.assertTrue(window.create_file_dialog.call_args.kwargs['allow_multiple'])
    def test_order_and_duplicates(self):
        window = Mock()
        window.create_file_dialog.return_value = ('/tmp/Q2.mp4', '/tmp/Q1.mp4', '/tmp/Q2.mp4')
        self.assertEqual(choose_video_paths(window, SimpleNamespace(OPEN_DIALOG=7)), ['/tmp/Q2.mp4', '/tmp/Q1.mp4'])

    def test_cancel_legacy(self):
        window = Mock()
        window.create_file_dialog.return_value = None
        self.assertEqual(choose_video_paths(window, SimpleNamespace(OPEN_DIALOG=7)), [])
        self.assertEqual(window.create_file_dialog.call_args.args, (7,))
    def test_single_string_not_split(self):
        window = Mock()
        window.create_file_dialog.return_value = '/tmp/Q1.mp4'
        self.assertEqual(choose_video_paths(window, SimpleNamespace(OPEN_DIALOG=7)), ['/tmp/Q1.mp4'])

if __name__ == '__main__':
    unittest.main()
