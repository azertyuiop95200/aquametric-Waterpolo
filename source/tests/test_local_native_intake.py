import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from local_native_intake import submit_native_selection, submit_native_drop

class NativeIntakeTest(unittest.TestCase):
    def test_confirm_cancel_and_invalid(self):
        paths = [str(Path.cwd() / n) for n in ('Q2.mp4', 'Q1.mp4')]
        window, submit = Mock(), Mock(return_value='job')
        api = SimpleNamespace(OPEN_DIALOG=7)
        window.create_file_dialog.side_effect = [None, [paths[0], 'relative.mp4'], paths + paths[:1]]
        self.assertIsNone(submit_native_selection(window, api, submit))
        with self.assertRaises(ValueError):
            submit_native_selection(window, api, submit)
        submit.assert_not_called()
        self.assertEqual(submit_native_selection(window, api, submit), 'job')
        submit.assert_called_once_with(paths)

    def test_drop_atomic_and_ordered(self):
        paths = [str(Path.cwd() / n) for n in ('Q2.mp4', 'Q1.mp4')]
        submit = Mock(return_value='job')
        def event(files):
            return {'dataTransfer': {'files': files}}
        self.assertIsNone(submit_native_drop(event([]), submit))
        with self.assertRaises(ValueError):
            submit_native_drop(event([{'pywebviewFullPath': paths[0]}, {}]), submit)
        submit.assert_not_called()
        self.assertEqual(submit_native_drop(event([{'pywebviewFullPath': p} for p in paths + paths[:1]]), submit), 'job')
        submit.assert_called_once_with(paths)
