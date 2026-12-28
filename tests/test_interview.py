import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import create_app as _create_app

def create_app(*args, **kwargs):
    return _create_app(*args, auth_required=False, **kwargs)

from app.workflow import DemoSelector, Workflow


class TestInterview(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db = Path(directory) / "test.db"
        self.client = self.enterContext(TestClient(create_app(self.db, Workflow(DemoSelector()))))

    def begin(self):
        result = self.client.post("/v1/interviews",json={})
        self.assertEqual(result.status_code,201)
        state = result.json()
        return f"/v1/cases/{state['case_id']}", state

    def test_complete_resume_and_draft(self):
        path,state = self.begin()
        self.assertEqual(self.client.post(path+"/draft").status_code,409)
        self.assertEqual(self.client.post(path+"/review",json={"decision":"accept"}).status_code,409)
        for answer in ("fatigue","unknown","none","unknown"):
            question = state["next_question"]["id"]
            response = self.client.post(path+"/interview/reply",json={"question_id":question,"option_id":answer})
            self.assertEqual(response.status_code,200)
            state = response.json()
        self.assertTrue(state["complete"])
        self.assertIsNone(state["next_question"])
        with TestClient(create_app(self.db,Workflow(DemoSelector()))) as restarted:
            self.assertEqual(restarted.get(path+"/interview").json(),state)
            draft = restarted.post(path+"/draft").json()
            self.assertEqual(draft["intake_answers"],state["answers"])
            self.assertEqual(draft["missing_fields"],["Onset","Allergy history"])
            self.assertEqual(len(draft["facts"]),2)
            self.assertEqual(restarted.post(path+"/review",json={"decision":"accept"}).status_code,200)

    def test_reject_free_text_and_wrong_order(self):
        path,state = self.begin()
        endpoint = path+"/interview/reply"
        self.assertEqual(self.client.post(endpoint,json={"question_id":"concern","option_id":"real patient","free_text":"example"}).status_code,422)
        self.assertEqual(self.client.post(endpoint,json={"question_id":"concern","option_id":"arbitrary"}).status_code,422)
        self.assertEqual(self.client.post(endpoint,json={"question_id":"onset","option_id":"recent"}).status_code,409)
        self.assertEqual(self.client.get(path+"/interview").json(),state)

    def test_intake_page_served(self):
        self.assertEqual(self.client.get("/intake").status_code,200)
        self.assertEqual(self.client.get("/assets/intake.js").status_code,200)
