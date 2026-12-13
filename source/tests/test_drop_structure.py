import unittest
from local_native_picker import dropped_video_paths

class DropStructureTest(unittest.TestCase):
    def test_malformed(self):
        for event in (None, [], {}, {'dataTransfer': {}},  {'dataTransfer': None}, {'dataTransfer': {'files': None}}, {'dataTransfer': {'files': [None]}}, {'dataTransfer': {'files': 'bad'}}):
            with self.subTest(event=event), self.assertRaisesRegex(ValueError, 'sélection native'):
                dropped_video_paths(event)
    def test_valid(self):
        self.assertEqual(dropped_video_paths({'dataTransfer': {'files': [{'pywebviewFullPath':'/tmp/Q2.mp4'}, {'pywebviewFullPath':'/tmp/Q1.mp4'}]}}), ['/tmp/Q2.mp4','/tmp/Q1.mp4'])
    def test_empty(self):
        self.assertEqual(dropped_video_paths({'dataTransfer': {'files': []}}), [])
