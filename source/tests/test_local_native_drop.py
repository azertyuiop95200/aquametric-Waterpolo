import unittest
from local_native_picker import dropped_video_paths

class DropTest(unittest.TestCase):
    def test_order_and_duplicates(self):
        self.assertEqual(dropped_video_paths({'dataTransfer': {'files': [{'pywebviewFullPath':'/tmp/Q2.mp4'}, {'pywebviewFullPath':'/tmp/Q1.mp4'}, {'pywebviewFullPath':'/tmp/Q2.mp4'}]}}), ['/tmp/Q2.mp4','/tmp/Q1.mp4'])
    def test_missing_native_path(self):
        with self.assertRaisesRegex(ValueError, 'sélection native'):
            dropped_video_paths({'dataTransfer': {'files': [{'name':'Q1.mp4'}]}})
    def test_empty(self):
        self.assertEqual(dropped_video_paths({'dataTransfer': {'files': []}}), [])
