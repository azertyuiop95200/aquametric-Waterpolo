import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from local_native_picker import choose_video_paths

class PickerStructureTest(unittest.TestCase):
    def pick(self, value):
        window = Mock()
        window.create_file_dialog.return_value = value
        return choose_video_paths(window, SimpleNamespace(OPEN_DIALOG=7))

    def test_malformed(self):
        for value in (0, 1, False, {}, {'/tmp/Q1.mp4': 1}, '', [None], ['relative.mp4']):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'sélection native'):
                self.pick(value)

    def test_confirmed_or_cancelled(self):
        for value in (None, [], ()):
            self.assertEqual(self.pick(value), [])
        self.assertEqual(self.pick(['/tmp/Q2.mp4', '/tmp/Q1.mp4']), ['/tmp/Q2.mp4', '/tmp/Q1.mp4'])
