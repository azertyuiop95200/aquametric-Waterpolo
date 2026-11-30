import unittest
from unittest.mock import patch
from types import SimpleNamespace
from services.guest_ultimate import full_guest, guest_match_limit, upload_byte_limit, prohibit_paid_analysis

class GuestFullPolicy(unittest.TestCase):
    def test_full_mode(self):
        request=SimpleNamespace(session={"web_demo":True,"user_id":42})
        with patch.dict("os.environ",{"AQUAMETRIC_GUEST_FULL":"1","AQUAMETRIC_GUEST_MATCH_LIMIT":"0","AQUAMETRIC_GUEST_UPLOAD_MB":"250"}):
            self.assertTrue(full_guest(request))
            self.assertEqual(guest_match_limit(),0)
            self.assertEqual(upload_byte_limit(request,1024**3),250*1024**2)
            with self.assertRaises(Exception):
                prohibit_paid_analysis(request)
    def test_default(self):
        request=SimpleNamespace(session={"web_demo":True})
        with patch.dict("os.environ",{"AQUAMETRIC_GUEST_FULL":"0"}):
            self.assertFalse(full_guest(request))
            self.assertEqual(guest_match_limit(),3)
            self.assertEqual(upload_byte_limit(request,1024**3),30*1024**2)


class GuestAiOptIn(unittest.TestCase):
    def test_opt_in_with_session_budget(self):
        from services.guest_ultimate import paid_analysis_allowed
        request=SimpleNamespace(session={"web_demo":True,"user_id":7})
        with patch.dict("os.environ",{"AQUAMETRIC_GUEST_AI":"1","AQUAMETRIC_GUEST_AI_MINUTES":"30"}):
            prohibit_paid_analysis(request, 20*60)
            self.assertTrue(paid_analysis_allowed(request, 9*60))
            with self.assertRaises(Exception):
                prohibit_paid_analysis(request, 5*60)
    def test_off_by_default_and_accounts_unaffected(self):
        from services.guest_ultimate import paid_analysis_allowed
        with patch.dict("os.environ",{"AQUAMETRIC_GUEST_AI":"0"}):
            self.assertFalse(paid_analysis_allowed(SimpleNamespace(session={"web_demo":True}), 60))
            self.assertTrue(paid_analysis_allowed(SimpleNamespace(session={"user_id":3}), 10**6))


class GuestAiRouteGate(unittest.TestCase):
    def test_owned_match_gate_follows_guest_ai_option(self):
        from analysis_product_routes import _owned_match
        from fastapi import HTTPException
        def call(path):
            request=SimpleNamespace(session={"web_demo":True,"user_id":1},method="POST",url=SimpleNamespace(path=path))
            db=SimpleNamespace(get=lambda model,ident:SimpleNamespace(id=1,owner_id=1))
            return _owned_match(1,request,db)
        with patch.dict("os.environ",{"AQUAMETRIC_GUEST_AI":"0"}):
            with self.assertRaises(HTTPException) as ctx:
                call("/matches/1/analysis/youtube/direct")
            self.assertEqual(ctx.exception.status_code,403)
        with patch.dict("os.environ",{"AQUAMETRIC_GUEST_AI":"1"}):
            call("/matches/1/analysis/youtube/direct")
            with self.assertRaises(HTTPException):
                call("/matches/1/analysis/evidence-pack")
