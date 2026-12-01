import unittest
import re

# Independent fixture: never derive the expected release from /health.
def verify_release(expected, health):
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError("independent release SHA required")
    if health.get("ok") is not True or health.get("git_commit") != expected:
        raise AssertionError("live release mismatch")

class ReleaseGateContract(unittest.TestCase):
    def test_exact(self):
        verify_release("a"*40, {"ok": True, "git_commit": "a"*40})
    def test_drift(self):
        with self.assertRaises(AssertionError):
            verify_release("a"*40, {"ok": True, "git_commit": "b"*40})
    def test_missing(self):
        with self.assertRaises(AssertionError):
            verify_release("a"*40, {"ok": True})
    def test_unhealthy(self):
        with self.assertRaises(AssertionError):
            verify_release("a"*40, {"ok": False, "git_commit": "a"*40})
    def test_unpinned(self):
        with self.assertRaises(ValueError):
            verify_release("", {"ok": True})

if __name__ == "__main__":
    unittest.main()
