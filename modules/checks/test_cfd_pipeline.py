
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
from cfd_pipeline import CFDPipeline, Config, extract_frames, parse_dictionary, fill_template

def answer(confident=False, forced=False):
    return {"Confidence": confident, "Answer": "A" if confident or forced else "No Answer",
            "Time Period": [[0, 55]] if confident else "No Time", "Reason": "test evidence"}

def route(yes):
    return {"Confidence": True, "Answer": "YES" if yes else "NO", "Time Period": "No Time", "Reason": "test"}

class FakeClient:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))
    def create(self, **kwargs):
        self.requests.append(kwargs)
        if not self.outputs:
            raise AssertionError("Unexpected extra API call")
        value = self.outputs.pop(0)
        return SimpleNamespace(choices=[SimpleNamespace(
            finish_reason="stop",
            message=SimpleNamespace(content=value if isinstance(value, str) else json.dumps(value))
        )], usage=None)

def fake_frames(video, event, config):
    return [{"timestamp": event["start_seconds"] + i*10,
             "data_url": "data:image/jpeg;base64,TEST"} for i in range(8)]

class PipelineTests(unittest.TestCase):
    def test_parser_outer_percent_and_preamble_fence(self):
        expected=answer(True)
        raw=json.dumps(expected)
        self.assertEqual(parse_dictionary('{%'+raw[1:-1]+'%}'),expected)
        self.assertEqual(parse_dictionary('Some explanation before the result.\n'+chr(96)*3+'json\n'+raw+'\n'+chr(96)*3),expected)
        with self.assertRaises(ValueError):
            parse_dictionary(chr(96)*3+'json\n'+raw+'\n'+chr(96)*3+'\n'+chr(96)*3+'json\n'+raw+'\n'+chr(96)*3)

    def test_visual_evidence_instruction_is_present_only_with_frames(self):
        pipeline,client=self.make_pipeline([answer(False),answer(False),route(True),answer(True)])
        result=pipeline.run('Where is the object?',{'A':'left','B':'right'})
        self.assertEqual(result['termination'],'visual_confident')
        requests=pipeline.client.requests
        first=requests[0]['messages'][0]['content'][-1]['text']
        last=requests[-1]['messages'][0]['content'][-1]['text']
        self.assertNotIn('Additional visual evidence:',first)
        self.assertIn('Additional visual evidence:',last)
        self.assertIn('use both these frames',last)

    def test_program_time_notes_reach_model(self):
        pipeline,client=self.make_pipeline([answer(True)],config=Config(normalize_question_times=True))
        record=pipeline.run('At 13:15, where?',{'A':'left','B':'right'})
        self.assertEqual(record['question'],'At 13:15, where?')
        self.assertEqual(record['time_conversions'][0]['seconds'],795)
        self.assertIn('795 seconds',client.requests[0]['messages'][0]['content'][-1]['text'])

    def test_forced_clip_pass_overrides_confident_story(self):
        revised=answer(True);revised['Answer']='B'
        pipeline,client=self.make_pipeline([answer(True),revised],config=Config(require_clip_read=True))
        record=pipeline.run('Question?',{'A':'One','B':'Two'})
        self.assertEqual(record['answer']['Answer'],'B')
        self.assertEqual(record['termination'],'clip_confident')
        self.assertEqual(len(client.requests),2)
        self.assertEqual(record['clip_memory_reads'][0]['clip_count'],1)
        self.assertIn('More details:',client.requests[1]['messages'][0]['content'][-1]['text'])
        self.assertTrue(any(t['role']=='story_answer_deferred' for t in record['trace']))

    def test_forced_clip_failure_does_not_return_coarse_success(self):
        pipeline,client=self.make_pipeline([answer(True),{'event_id':999,'Reason':'invalid'},{'event_id':999,'Reason':'invalid'}],count=2,config=Config(require_clip_read=True))
        with self.assertRaises(ValueError):pipeline.run('Question?',{'A':'One','B':'Two'})
        self.assertIsNone(pipeline.last_record['termination'])
        self.assertIsNotNone(pipeline.last_record['error'])
        self.assertFalse(pipeline.last_record['clip_memory_reads'])

    def test_require_clip_read_needs_boolean(self):
        with self.assertRaises(ValueError):Config(require_clip_read='true')

    def make_pipeline(self, outputs, count=1, config=None):
        temporary = tempfile.TemporaryDirectory(prefix="cfd-loop-test-")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        video = project_join(root, "test.mp4")
        video.touch()
        for folder in ["events_original_prompt", "clips_original_prompt", "prompt"]:
            (project_join(root, folder)).mkdir()
        for i in range(count):
            common = {"video": str(video), "start_seconds": i*100,
                      "end_seconds": (i+1)*100, "caption": f"cached evidence {i}"}
            (project_join(root, "events_original_prompt")/f"event_{i}.json").write_text(
                json.dumps(dict(common, event_id=i)))
            (project_join(root, "clips_original_prompt")/f"clip_{i}.json").write_text(json.dumps(common))
        (project_join(root, "prompt/answer_prompt_original.txt")).write_text(
            "{Current Memory List (Time Period + Content Description)}\n{Question and\nOptions}")
        client = FakeClient(outputs)
        pipeline = CFDPipeline(client, "mock", video, root, project_join(root, "prompt"), project_join(root, "results"),
                               config=config, frame_extractor=fake_frames, progress=lambda s: None)
        return pipeline, client

    def test_story_early_exit(self):
        p,c = self.make_pipeline([answer(True)])
        result = p.run("Question?", {"A":"One", "B":"Two"})
        self.assertEqual(result["termination"], "story_confident")
        self.assertEqual(len(c.requests), 1)
        self.assertEqual(result["frames_extracted"], 0)
        self.assertTrue(p.last_output.exists())

    def test_clip_enrichment(self):
        p,c = self.make_pipeline([answer(), answer(True)])
        result = p.run("Question?", {"A":"One","B":"Two"})
        self.assertEqual(result["termination"], "clip_confident")
        self.assertIn("More details:", c.requests[1]["messages"][0]["content"][-1]["text"])
        self.assertEqual(result["explored_event_ids"], [0])

    def test_visual_branch(self):
        p,c = self.make_pipeline([answer(),answer(),route(True),answer(True)])
        result = p.run("Question?", {"A":"One","B":"Two"})
        self.assertEqual(result["termination"],"visual_confident")
        self.assertEqual(result["frames_extracted"],8)
        images=[x for x in c.requests[-1]["messages"][0]["content"] if x["type"]=="image_url"]
        self.assertEqual(len(images),8)

    def test_no_route_forces_answer_without_images(self):
        p,c = self.make_pipeline([answer(),answer(),route(False),answer(False,True)])
        result=p.run("Question?",{"A":"One","B":"Two"})
        self.assertEqual(result["termination"],"budget_fallback")
        self.assertFalse(result["answer"]["Confidence"])
        self.assertEqual(result["frames_extracted"],0)

    def test_fifo_capacity_and_cumulative_enrichment(self):
        sequence=[answer()]
        for i in range(3):
            if i<2:
                sequence.append({"event_id":i,"Reason":"test"})
            sequence.extend([answer(),route(True),answer()])
        sequence.append(answer(True))
        p,c=self.make_pipeline(sequence,count=3)
        result=p.run("Question?",{"A":"One","B":"Two"})
        self.assertEqual(result["frames_extracted"],24)
        visual_counts=[len(t["frame_timestamps"]) for t in result["trace"] if t["role"]=="visual_answer"]
        self.assertEqual(visual_counts,[8,16,16])
        self.assertEqual(result["frames_submitted"],56)
        final_content=c.requests[-1]["messages"][0]["content"]
        self.assertEqual(final_content[-1]["text"].count("More details:"),3)
        timestamps=[t for t in result["trace"] if t["role"]=="visual_answer"][-1]["frame_timestamps"]
        self.assertGreaterEqual(min(timestamps),100)

    def test_router_no_clears_prior_frames(self):
        sequence=[answer(),{"event_id":0},answer(),route(True),answer(),
                  answer(),route(False),answer(True)]
        p,c=self.make_pipeline(sequence,count=2)
        result=p.run("Question?",{"A":"One","B":"Two"})
        self.assertEqual(result["frames_submitted"],8)
        self.assertEqual(result["trace"][-1]["frame_timestamps"],[])

    def test_iteration_budget(self):
        sequence=[answer()]
        for i in range(5):
            sequence.extend([{"event_id":i},answer(),route(False)])
        sequence.append(answer(True))
        p,c=self.make_pipeline(sequence,count=7)
        result=p.run("Question?",{"A":"One","B":"Two"})
        self.assertEqual(result["iterations"],5)
        self.assertEqual(result["explored_event_ids"],list(range(5)))

    def test_original_localization_and_router_templates(self):
        p,c=self.make_pipeline([answer(),{"Time Period":[[100,200]]},
                               answer(),route(False),answer(True)],count=2,
                              config=Config(max_iterations=1))
        p.localization_path.write_text(
            "{video length}\n{Current Memory List (Time Period + Content Description)}\n"
            "{Question and Options}\n{Already Searched Time Periods}")
        p.router_path.write_text("{start} {end} {Event Memory} {Reason} {Question and Options}")
        p=CFDPipeline(c,"mock",p.video_path,p.cache_dir,p.prompt_dir,p.output_dir,
                      config=p.config,frame_extractor=fake_frames,progress=lambda s:None)
        result=p.run("Question?",{"A":"One","B":"Two"})
        self.assertEqual(result["explored_event_ids"],[1])
        self.assertEqual(result["prompt_sources"]["router"],"user_provided_original")

    def test_repeated_query_does_not_reuse_old_state(self):
        p,c=self.make_pipeline([answer(True),answer(),answer(True)])
        p.run("First?",{"A":"One","B":"Two"})
        result=p.run("Second?",{"A":"One","B":"Two"})
        self.assertEqual(result["explored_event_ids"],[0])
        self.assertEqual(result["iterations"],1)

    def test_invalid_event_twice_uses_fallback_without_arbitrary_selection(self):
        p,c=self.make_pipeline([answer(),{"event_id":999},{"event_id":999},answer(False,True)],count=2)
        record=p.run("Question?",{"A":"One","B":"Two"})
        self.assertIsNone(record["error"])
        self.assertEqual(record["termination"],"budget_fallback")
        self.assertEqual(record["explored_event_ids"],[])
        self.assertFalse(record["answer"]["Confidence"])
        self.assertEqual(len(c.requests),4)
        rejected=[t for t in record["trace"] if t["role"]=="localization_selection_rejected"]
        self.assertEqual(len(rejected),2)
        self.assertEqual([x["will_retry"] for x in rejected],[True,False])

    def test_localizer_hides_explored_descriptions_but_answer_memory_retains_them(self):
        p,c=self.make_pipeline([{"event_id":1}],count=3)
        tried={0};bank={0:[p.clips[0]]};state={"trace":[],"frames_submitted":0,"retrieval_gap":"Need new evidence"}
        event=p._localize("Question?",tried,bank,state)
        self.assertEqual(event["event_id"],1)
        prompt=c.requests[0]["messages"][0]["content"][-1]["text"]
        self.assertNotIn("cached evidence 0",prompt)
        self.assertNotIn("event_id=0",prompt)
        self.assertIn("cached evidence 1",prompt)
        self.assertEqual(prompt.count("cached evidence 1"),1)
        self.assertIn("cached evidence 0",p._memory(bank))
        self.assertEqual(tried,{0})
        self.assertEqual(state["trace"][-1]["candidate_event_ids"],[1,2])

    def test_explored_id_retried_once_then_valid_choice(self):
        p,c=self.make_pipeline([{"event_id":0},{"event_id":2}],count=3)
        state={"trace":[],"frames_submitted":0}
        self.assertEqual(p._localize("Question?",{0},{},state)["event_id"],2)
        self.assertEqual(len(c.requests),2)
        self.assertIn("previous selection was rejected",c.requests[1]["messages"][0]["content"][-1]["text"])
        rejected=[t for t in state["trace"] if t["role"]=="localization_selection_rejected"]
        self.assertEqual(rejected[0]["returned_selection"]["event_id"],0)

    def test_bad_id_types_retried_without_coercion(self):
        for invalid in [True,"1",1.0,999]:
            with self.subTest(invalid=invalid):
                p,c=self.make_pipeline([{"event_id":invalid},{"event_id":1}],count=3)
                self.assertEqual(p._localize("Question?",{0},{},{"trace":[],"frames_submitted":0})["event_id"],1)
                self.assertEqual(len(c.requests),2)

    def test_explored_interval_retried_then_exact_allowed_interval(self):
        p,c=self.make_pipeline([{"Time Period":[[0,100]]},{"Time Period":[[100,200]]}],count=3)
        self.assertEqual(p._localize("Question?",{0},{},{"trace":[],"frames_submitted":0})["event_id"],1)
        self.assertEqual(len(c.requests),2)

    def test_no_candidates_or_only_one_need_no_api(self):
        p,c=self.make_pipeline([],count=2)
        self.assertIsNone(p._localize("Question?",{0,1},{},{"trace":[],"frames_submitted":0}))
        self.assertEqual(p._localize("Question?",{0},{},{"trace":[],"frames_submitted":0})["event_id"],1)
        self.assertEqual(len(c.requests),0)

    def test_mixed_parser_and_literal_safety(self):
        value=parse_dictionary('{"Confidence":true,"Time Period":[(0,55)],"Reason":"true stays"}')
        self.assertIs(value["Confidence"],True)
        self.assertEqual(value["Reason"],"true stays")
        with self.assertRaises((ValueError,SyntaxError)):
            parse_dictionary('{"x":__import__("os").system("echo bad")}')
        with self.assertRaises((ValueError,SyntaxError)):
            parse_dictionary('{"x":unknown}')

    def test_template_insertion_is_not_recursive(self):
        result=fill_template("{a} {b}",{"{a}":"{b}","{b}":"value"})
        self.assertEqual(result,"{b} value")

    def test_config_validation(self):
        with self.assertRaises(ValueError):
            Config(max_iterations=0)


class OriginalAnswerInstallTests(unittest.TestCase):
    def setUp(self):
        import cfd_pipeline, cfd_json_output
        self.saved_pipeline = cfd_pipeline.CFDPipeline
        self.saved_router = cfd_json_output.ROUTER_CONTRACT
        self.addCleanup(setattr, cfd_pipeline, 'CFDPipeline', self.saved_pipeline)
        self.addCleanup(setattr, cfd_json_output, 'ROUTER_CONTRACT', self.saved_router)
        self.base, _ = PipelineTests.make_pipeline(self, [])

    def install_for(self, name):
        from cfd_original_answer_ktv_five import install
        from project_paths import project_root
        out = self.base.cache_dir / name
        prompts = out / 'prompt'
        prompts.mkdir(parents=True, exist_ok=True)
        (prompts / 'answer_prompt_original.txt').write_text(
            name + '\n{Current Memory List (Time Period + Content Description)}\n{Question and Options}')
        for source, target in [('localization_prompt_original.txt', 'localization_prompt_original.txt'),
                               ('route_prompt.txt', 'router_prompt_original.txt')]:
            (prompts / target).write_text((project_root() / 'prompt' / source).read_text())
        return install(out)

    def pipeline_for(self, cls, outputs, name):
        client = FakeClient(outputs)
        return cls(client, 'mock', self.base.video_path, self.base.cache_dir,
                   self.base.prompt_dir, self.base.cache_dir / name, frame_extractor=fake_frames,
                   progress=lambda _: None), client

    def test_repeated_install_keeps_one_answer_adapter(self):
        for number in range(3):
            cls = self.install_for('same')
            pipeline, client = self.pipeline_for(cls, [answer(True)], 'result' + str(number))
            record = pipeline.run('Question?', {'A': 'One', 'B': 'Two'})
            self.assertEqual(record['termination'], 'story_confident')
            self.assertEqual(len(client.requests), 1)
            self.assertEqual(sum(t['role'] == 'original_answer_prompt_applied' for t in record['trace']), 1)

    def test_switch_run_directory_preserves_each_prompt_snapshot(self):
        first = self.install_for('first_snapshot')
        second = self.install_for('second_snapshot')
        for cls, name in [(first, 'first_snapshot'), (second, 'second_snapshot')]:
            pipeline, client = self.pipeline_for(cls, [answer(True)], name + '_results')
            pipeline.run('Question?', {'A': 'One', 'B': 'Two'})
            text = client.requests[0]['messages'][0]['content'][-1]['text']
            self.assertIn(name, text)
            self.assertNotIn('Evidence sufficiency guard', text)

    def test_repeated_install_preserves_visual_branch(self):
        self.install_for('same')
        cls = self.install_for('same')
        pipeline, client = self.pipeline_for(cls, [answer(), answer(), route(True), answer(True)], 'visual_results')
        record = pipeline.run('Question?', {'A': 'One', 'B': 'Two'})
        self.assertEqual(record['termination'], 'visual_confident')
        self.assertEqual(len(client.requests), 4)
        self.assertEqual(record['frames_submitted'], 8)
        self.assertTrue(record['clip_memory_reads'])

if __name__=="__main__":
    unittest.main()

