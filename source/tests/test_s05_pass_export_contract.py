"""Synthetic persisted report contract; no sporting accuracy claim."""
import csv
import io
import json
import tempfile
import zipfile
from pathlib import Path
from sqlalchemy.orm import Session
from models import Match
from services.analysis_product import build_analysis_zip
from test_pass_control_http import PassControlHTTPTests

class S05PassExportContract(PassControlHTTPTests):
    def assert_concordance(self):
        v = self.qa.snapshot()["video_actions"]
        with tempfile.TemporaryDirectory() as tmp, Session(self.qa.engine) as db:
            with zipfile.ZipFile(build_analysis_zip(db, db.get(Match, 10), Path(tmp))) as z:
                def read(suffix):
                    return z.read(next(n for n in z.namelist() if n.endswith(suffix))).decode()
                # JSON object keys are strings; compare the actual wire representation.
                self.assertEqual(json.loads(read("pass_control.json")),
                                 json.loads(json.dumps({k:v[k] for k in ("pass_ledger","ball_control")})))
                edges = list(csv.DictReader(io.StringIO(read("pass_network.csv"))))
                expected = [dict(side=s, **r) for s,t in v["pass_ledger"]["teams"].items() for r in t["network"]]
                self.assertEqual(edges, [{k:str(x) for k,x in r.items()} for r in expected])
                intervals = list(csv.DictReader(io.StringIO(read("ball_control_intervals.csv"))))
                self.assertEqual(intervals, [{k:"" if x is None else str(x) for k,x in r.items()} for r in v["ball_control"]["intervals"]])
        for url in (self.qa.report, self.qa.export):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn('id="passControl"', response.text)
            self.assertIn("Non mesuré", response.text)
        return v

    def test_s05_nonempty(self):
        self.save()
        v = self.assert_concordance()
        self.assertEqual(v["pass_ledger"]["teams"]["for"]["unattributed_passers"], 0)
        self.assertEqual(v["ball_control"]["observed_video_seconds"], 2.)

    def test_s05_missing(self):
        v = self.assert_concordance()
        for t in v["pass_ledger"]["teams"].values():
            self.assertIsNone(t["unattributed_passers"])
            self.assertIsNone(t["unattributed_receivers"])
            self.assertIsNone(t["attempts"])
        self.assertEqual(v["ball_control"]["intervals"], [])

    def test_s05_legacy_unattributed_receiver(self):
        # A completed pass without receiver evidence is not an observed zero.
        from test_pass_control_http import action, payload
        p = payload()
        p.pop("ball_control")
        p["actions"] = [action(1., "pass_complete")]
        self.save(p)
        v = self.assert_concordance()
        t = v["pass_ledger"]["teams"]["for"]
        self.assertEqual(t["completed"], 1)
        self.assertEqual(t["unattributed_passers"], 0)
        self.assertEqual(t["unattributed_receivers"], 1)
        self.assertEqual(t["network"], [])
        self.assertIsNone(v["ball_control"]["teams"]["for"]["control_video_seconds"])
        self.assertIsNone(v["pass_ledger"]["teams"]["against"]["unattributed_receivers"])
