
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
import copy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from cfd_mcq_test import MCQIndexTester
from cfd_mcq_visual import retry_visual, question_times, plan_frames, compare_visual

class Client:
    def __init__(self,outputs):
        self.outputs=list(outputs);self.requests=[]
        self.chat=SimpleNamespace(completions=SimpleNamespace(create=self.create))
    def create(self,**kwargs):
        self.requests.append(kwargs)
        value=self.outputs.pop(0)
        return SimpleNamespace(model="mock",usage=None,choices=[SimpleNamespace(
            finish_reason="stop",message=SimpleNamespace(content=json.dumps(value)))])
def uncertain():
    return {"Confidence":False,"Answer":"No Answer","Time Period":"No Time","Reason":"Subtitle missing from index"}
def yes():
    return {"Confidence":True,"Answer":"YES","Time Period":"No Time","Reason":"Need visible text"}
def confident():
    return {"Confidence":True,"Answer":"C","Time Period":[[90,120]],"Reason":"Visible subtitle"}

class VisualTests(unittest.TestCase):
    def fixture(self,outputs):
        t=tempfile.TemporaryDirectory(prefix="visual-mcq-");self.addCleanup(t.cleanup)
        r=Path(t.name);video=r/"video.mp4";video.touch()
        (r/"index.json").write_text(json.dumps([{"clip_id":3,"video":str(video),
            "start_seconds":90,"end_seconds":120,"caption":"A round pastry."}]))
        (r/"questions.json").write_text(json.dumps([{"id":"Q10","question":"约1分38秒，字幕称为什么？",
            "options":{"A":"a","B":"b","C":"c","D":"d"}}]))
        (r/"prompt.txt").write_text("PAPER {Current Memory List (Time Period + Content Description)} QUESTION {Question and Options}")
        client=Client(outputs)
        tester=MCQIndexTester(client,"mock",r/"index.json",r/"questions.json",r/"prompt.txt",r/"out",progress=lambda s:None)
        baseline={**tester.fingerprints,"results":[{"id":"Q10","status":"ok","answer":uncertain()}]}
        def frames(video,targets,directory,origin=None):
            return [{"timestamp":t,"data_url":"data:image/jpeg;base64,TEST","path":"mock"} for t in targets]
        return tester,client,baseline,video,frames,r

    def test_question_timestamps(self):
        self.assertEqual(question_times("约9分53秒"),[593])
        self.assertEqual(question_times("4分30秒至5分20秒"),[270,320])
        self.assertEqual(question_times("01:38"),[98])

    def test_explicit_anchor_added(self):
        self.assertEqual(plan_frames([{"start_seconds":570,"end_seconds":600}],[593]),[570,580,590,593])

    def test_frame_budget(self):
        times=plan_frames([{"start_seconds":0,"end_seconds":667}],[98,593])
        self.assertEqual(len(times),8)
        self.assertIn(98,times);self.assertIn(593,times)

    def test_visual_retry_and_original_baseline_preserved(self):
        tester,client,baseline,video,frames,r=self.fixture([yes(),confident()])
        before=copy.deepcopy(baseline)
        result=retry_visual(tester,baseline,video,["Q10"],frame_reader=frames)
        self.assertEqual(baseline,before)
        self.assertEqual(result["results"][0]["visual_answer"]["Answer"],"C")
        self.assertEqual(len(client.requests),2)
        route_prompt=client.requests[0]["messages"][0]["content"][-1]["text"]
        self.assertIn("Burned-in subtitles are readable pixels",route_prompt)
        self.assertIn("exact_question_timestamps_available",route_prompt)
        self.assertIn("98.0",route_prompt)
        self.assertNotIn("video_reference_answer",route_prompt)
        content=client.requests[1]["messages"][0]["content"]
        self.assertEqual(sum(x["type"]=="image_url" for x in content),4)
        self.assertTrue(content[-1]["text"].startswith("PAPER "))
        self.assertTrue(tester.last_visual_output.exists())

    def test_router_declines_without_frames(self):
        decline=dict(yes(),Answer="NO")
        tester,client,baseline,video,frames,r=self.fixture([decline])
        def reject(*args,**kwargs):raise AssertionError("Must not extract")
        result=retry_visual(tester,baseline,video,["Q10"],frame_reader=reject)
        self.assertEqual(result["results"][0]["status"],"router_declined")
        self.assertEqual(len(client.requests),1)

    def test_confident_baseline_not_retried(self):
        tester,client,baseline,video,frames,r=self.fixture([])
        baseline["results"][0]["answer"]=confident()
        with self.assertRaises(ValueError):retry_visual(tester,baseline,video,["Q10"],frame_reader=frames)
        self.assertEqual(len(client.requests),0)

    def test_fingerprint_mismatch_prevents_api_call(self):
        tester,client,baseline,video,frames,r=self.fixture([])
        baseline["index_sha256"]="wrong"
        with self.assertRaises(ValueError):retry_visual(tester,baseline,video,["Q10"],frame_reader=frames)
        self.assertEqual(len(client.requests),0)

    def test_scoring_uses_video_answer_after_visual_evidence(self):
        tester,client,baseline,video,frames,r=self.fixture([yes(),confident()])
        result=retry_visual(tester,baseline,video,["Q10"],frame_reader=frames)
        ref=r/"refs.json";ref.write_text(json.dumps({"answers":[{"id":"Q10","video_answer":"C","index_expected_confidence":False}]}))
        scored=compare_visual(baseline,result,ref)
        self.assertEqual(scored["summary"]["before_video_answer_hits"],0)
        self.assertEqual(scored["summary"]["after_video_answer_hits"],1)

if __name__=="__main__":unittest.main()

