import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf
from fastapi.testclient import TestClient

from app.main import create_app as _create_app

def create_app(*args, **kwargs):
    return _create_app(*args, auth_required=False, **kwargs)

from app.reports import ExtractionError, extract_report, generate_fixture


class TestExtraction(unittest.TestCase):
    def test_fixture_extraction_preserves_raw_values(self):
        pdf = generate_fixture()
        report = extract_report(pdf)
        self.assertEqual(report.sha256, sha256(pdf).hexdigest())
        self.assertEqual([o.value for o in report.observations], ["7.20","12.50","3.10"])
        self.assertEqual(report.page_count,1)
        with pymupdf.open(stream=pdf,filetype="pdf") as doc:
            for obs in report.observations:
                self.assertEqual(obs.source_page,1)
                self.assertIn(obs.source_text,doc[0].get_text())
                rect = pymupdf.Rect(obs.source_bbox)
                self.assertGreater(rect.width,0)
                self.assertGreater(rect.height,0)
                self.assertIn(obs.analyte,doc[0].get_textbox(rect + (-1,-1,1,1)))
                self.assertEqual(obs.verification,"pending")

    def test_malformed_input_blocked(self):
        with self.assertRaises(ExtractionError):
            extract_report(b"not a pdf")

    def test_missing_fixture_marker_blocked(self):
        with pymupdf.open() as doc:
            doc.new_page().insert_text((50,50),"Unmarked document")
            with self.assertRaises(ExtractionError):
                extract_report(doc.tobytes())


class TestReportAPI(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.path = Path(tmp) / "test.db"
        self.client = self.enterContext(TestClient(create_app(self.path)))

    def report_case(self):
        case = self.client.post("/v1/cases",json={"fixture":"demo-report"}).json()
        return f"/v1/cases/{case['id']}"

    def test_report_persistence_and_review_gate(self):
        path = self.report_case()
        self.assertIsNone(self.client.get(path+"/report").json())
        report = self.client.post(path+"/report").json()
        pdf = self.client.get(path+"/report/pdf")
        self.assertEqual(pdf.headers["content-type"],"application/pdf")
        self.assertEqual(sha256(pdf.content).hexdigest(),report["sha256"])
        self.assertEqual(self.client.post(path+"/report").json(),report)
        self.assertEqual(self.client.post(path+"/review",json={"decision":"accept"}).status_code,409)
        for item in report["observations"]:
            endpoint = path+"/report/observations/"+item["id"]+"/verify"
            self.assertEqual(self.client.post(endpoint,json={"decision":"verify"}).status_code,200)
            self.assertEqual(self.client.post(endpoint,json={"decision":"verify"}).status_code,409)
        self.assertEqual(self.client.post(path+"/review",json={"decision":"accept"}).status_code,200)
        with TestClient(create_app(self.path)) as new:
            result = new.get(path+"/report").json()
            self.assertTrue(all(o["verification"]=="verified" for o in result["observations"]))
            self.assertEqual(new.get(path+"/report/pdf").content,pdf.content)

    def test_rejected_field_blocks_acceptance(self):
        path = self.report_case()
        report = self.client.post(path+"/report").json()
        self.client.post(path+"/report/observations/"+report["observations"][0]["id"]+"/verify",json={"decision":"reject"})
        self.assertEqual(self.client.post(path+"/review",json={"decision":"accept"}).status_code,409)
        self.assertEqual(self.client.post(path+"/review",json={"decision":"reject"}).status_code,200)

    def test_intake_has_no_report(self):
        case = self.client.post("/v1/cases",json={"fixture":"demo-intake"}).json()
        self.assertEqual(self.client.post(f"/v1/cases/{case['id']}/report").status_code,404)

    def test_invalid_observation_decision(self):
        path = self.report_case()
        self.client.post(path+"/report")
        self.assertEqual(self.client.post(path+"/report/observations/DEMO-A/verify",json={"decision":"modify","value":"999"}).status_code,422)


if __name__ == "__main__":
    unittest.main()
