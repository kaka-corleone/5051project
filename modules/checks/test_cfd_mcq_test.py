
# Project-relative imports and child-process module search paths.
from pathlib import Path as _CFDBootPath
import sys as _CFDBootSys
_CFDBootRoot = next((_p for _p in _CFDBootPath(__file__).resolve().parents if (_p / "project_paths.py").is_file()), None)
if _CFDBootRoot is None:
    raise RuntimeError("Cannot locate project_paths.py; keep this file inside the CFD project")
if str(_CFDBootRoot) not in _CFDBootSys.path:
    _CFDBootSys.path.insert(0, str(_CFDBootRoot))
from project_paths import bootstrap as _cfd_bootstrap, project_root, project_join, runtime_python, transnet_python
_cfd_bootstrap()

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from cfd_mcq_test import MCQIndexTester, score_run

def answer(confident=True):
    return {"Confidence":confident,"Answer":"A" if confident else "No Answer",
            "Time Period":[[0,30]] if confident else "No Time","Reason":"Indexed evidence"}

class FakeClient:
    def __init__(self,outputs):
        self.outputs=list(outputs);self.requests=[]
        self.chat=SimpleNamespace(completions=SimpleNamespace(create=self.create))
    def create(self,**kwargs):
        self.requests.append(kwargs)
        value=self.outputs.pop(0)
        if isinstance(value,Exception):raise value
        return SimpleNamespace(choices=[SimpleNamespace(
            finish_reason="stop",message=SimpleNamespace(content=value if isinstance(value,str) else json.dumps(value)))],
            model="mock-resolved-version",usage=None)

class MCQTests(unittest.TestCase):
    def fixture(self,outputs):
        temp=tempfile.TemporaryDirectory(prefix="mcq-test-");self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        (project_join(root, "index.json")).write_text(json.dumps([{"start_seconds":0,"end_seconds":30,"caption":"Visible blue tram."}]))
        questions=[
            {"id":"Q01","question":"What is visible?","options":{"A":"A blue tram","B":"A red bus"},
             "video_answer":"DO_NOT_SEND","index_expected_confidence":True},
            {"id":"Q02","question":"How much is the fare?","options":{"A":"One","B":"Two"}}]
        (project_join(root, "questions.json")).write_text(json.dumps(questions))
        template="PAPER START\n{Current Memory List (Time Period + Content Description)}\nQUESTION {Question and\nOptions}\nPAPER END"
        (project_join(root, "prompt.txt")).write_text(template)
        (project_join(root, "answers.json")).write_text(json.dumps({"answers":[
            {"id":"Q01","video_answer":"A","index_expected_confidence":True},
            {"id":"Q02","video_answer":"B","index_expected_confidence":False}]}))
        client=FakeClient(outputs)
        tester=MCQIndexTester(client,"mock",project_join(root, "index.json"),project_join(root, "questions.json"),
                             project_join(root, "prompt.txt"),project_join(root, "out"),progress=lambda s:None)
        return tester,client,root

    def test_original_template_and_no_answer_leak(self):
        tester,client,root=self.fixture([])
        prompt=tester.make_prompt("Q01")
        self.assertEqual(prompt,"PAPER START\n[0.000, 30.000] seconds\nVisible blue tram.\n"
                         "QUESTION What is visible?\nOptions:\nA. A blue tram\nB. A red bus\nPAPER END")
        self.assertNotIn("DO_NOT_SEND",prompt)
        self.assertNotIn("index_expected_confidence",prompt)
        self.assertEqual(len(client.requests),0)

    def test_single_question_and_saved_output(self):
        tester,client,root=self.fixture([answer()])
        result=tester.run(["Q01"])
        self.assertEqual(len(client.requests),1)
        self.assertEqual(result["results"][0]["answer"]["Answer"],"A")
        self.assertEqual(result["status"],"complete")
        self.assertTrue(tester.last_output.exists())

    def test_batch_and_abstention_scoring(self):
        tester,client,root=self.fixture([answer(),answer(False)])
        result=tester.run()
        scored=score_run(result,project_join(root, "answers.json"))
        self.assertEqual(scored["summary"]["index_diagnostic_accuracy"],1.0)
        self.assertEqual(scored["summary"]["answer_coverage"],.5)
        self.assertEqual(scored["summary"]["correct_abstentions_on_index_gaps"],1)
        self.assertEqual(scored["summary"]["video_answer_hit_rate_all_questions"],.5)

    def test_mixed_boolean_and_tuple_format(self):
        tester,client,root=self.fixture([
            '{"Confidence":true,"Answer":"A","Time Period":[(0,30)],"Reason":"true remains quoted"}'])
        result=tester.run(["Q01"])
        self.assertEqual(result["results"][0]["answer"]["Time Period"],[[0,30]])

    def test_error_recorded_and_stops_batch(self):
        tester,client,root=self.fixture([RuntimeError("transport failed"),answer()])
        with self.assertRaises(RuntimeError):tester.run()
        self.assertEqual(len(client.requests),1)
        saved=json.loads(tester.last_output.read_text())
        self.assertEqual(saved["status"],"error")
        self.assertEqual(saved["results"][0]["error_type"],"RuntimeError")

    def test_unknown_ids_do_not_call_model(self):
        tester,client,root=self.fixture([])
        with self.assertRaises(ValueError):tester.run(["Q99"])
        with self.assertRaises(ValueError):tester.run(["Q01","Q01"])
        self.assertEqual(len(client.requests),0)

    def test_confident_guess_on_gap_fails_diagnostic(self):
        tester,client,root=self.fixture([answer()])
        scored=score_run(tester.run(["Q02"]),project_join(root, "answers.json"))
        self.assertEqual(scored["summary"]["index_diagnostic_accuracy"],0)
        self.assertEqual(scored["summary"]["correct_abstentions_on_index_gaps"],0)

    def test_invalid_option_rejected(self):
        invalid=answer();invalid["Answer"]="Z"
        tester,client,root=self.fixture([invalid])
        with self.assertRaises(ValueError):tester.run(["Q01"])
        self.assertEqual(json.loads(tester.last_output.read_text())["results"][0]["status"],"error")

if __name__=="__main__":unittest.main()

