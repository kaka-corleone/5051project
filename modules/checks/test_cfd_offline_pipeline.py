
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

import hashlib,json,tempfile,subprocess,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import cfd_caption_clips as clips
import cfd_caption_events as events
import cfd_offline_pipeline as pipeline

PROFILE="\n".join(["SCENE_OVERVIEW: scene","LOCATION_SEQUENCE: one","MAIN_ENTITIES: person",
"KEY_OBJECTS: cup","EVENT_FLOW: action","STATE_CHANGES: none","PROMINENT_TEXT: none",
"ANCHOR_MOMENTS: begin middle end","TAGS: cup"])
class OfflineTests(unittest.TestCase):
    def fixture(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        r=Path(tmp.name);(r/"prompt").mkdir();(r/"prompt/event_prompt_original.txt").write_text("Describe event")
        video=r/"tiny.mp4"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=blue:s=64x64:r=25",
                        "-t","2","-c:v","libx264",str(video)],check=True)
        seg=r/"seg";seg.mkdir()
        manifest={"video":str(video),"source_sha256":hashlib.sha256(video.read_bytes()).hexdigest(),
                  "duration_seconds":2,"video_metadata":{"timestamp_origin":0}}
        (seg/"manifest.json").write_text(json.dumps(manifest))
        (seg/"events.json").write_text(json.dumps([{"event_id":0,"start_seconds":0,"end_seconds":2,"duration_seconds":2}]))
        def create(**kw):
            if kw.get("stream"):
                return iter([SimpleNamespace(usage=None,choices=[SimpleNamespace(delta=SimpleNamespace(content=PROFILE),finish_reason="stop")])])
            return SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop",message=SimpleNamespace(content=PROFILE))],usage=None)
        client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        return r,video,seg,client

    def test_event_tag_bound_requires_complete_body(self):
        body=PROFILE.rsplit("TAGS:",1)[0]+"TAGS: "+", ".join("tag"+str(i) for i in range(65))
        bounded=clips.bound_event_tags(body)
        self.assertEqual(len(bounded.split("TAGS:")[1].split(",")),60)
        self.assertTrue(bounded.endswith("tag59"))
        self.assertIsNone(clips.bound_event_tags("TAGS: "+", ".join(["x"]*80)))

    def test_event_generation_and_resume(self):
        r,v,s,client=self.fixture()
        with patch.object(clips,"OpenAI",return_value=client):
            events.generate_events(v,r,s,r/"experiment")
        records=json.loads((r/"experiment/event_memory.json").read_text())
        self.assertEqual(len(records),1);self.assertEqual(len(records[0]["frame_timestamps"]),2)
        self.assertTrue((r/"experiment/events_original_prompt/event_0000.json").exists())
        with patch.object(client.chat.completions,"create",side_effect=AssertionError("Unexpected regeneration")):
            with patch.object(clips,"OpenAI",return_value=client):
                events.generate_events(v,r,s,r/"experiment")

    def test_wrong_video_rejected(self):
        r,v,s,client=self.fixture()
        data=json.loads((s/"manifest.json").read_text());data["source_sha256"]="wrong"
        (s/"manifest.json").write_text(json.dumps(data))
        with self.assertRaises(ValueError):events.generate_events(v,r,s,r/"experiment")

    def test_clip_default_output_unchanged(self):
        r,v,s,client=self.fixture()
        out=r/"cache/clips_original_prompt";out.mkdir(parents=True)
        config={"served_model":"mock","model":"mock","thumbnail_max_size":[64,64]}
        intervals=[{"clip_id":0,"start_seconds":0,"end_seconds":2,"duration_seconds":2}]
        manifest={"video_metadata":{"timestamp_origin":0}}
        with patch.object(clips,"OpenAI",return_value=client):
            clips._generate(v,r/"cache",out,intervals,manifest,"prompt",config,"test")
        self.assertTrue((out/"clip_000000.json").exists())
        self.assertTrue((r/"cache/clip_memory.json").exists())

    def test_resume_exhausted_legacy_retries(self):
        r,v,s,client=self.fixture()
        out=r/"cache/clips_original_prompt";out.mkdir(parents=True)
        (out/"_retry_state.json").write_text('{"0":3}')
        config={"served_model":"mock","model":"mock","thumbnail_max_size":[64,64]}
        intervals=[{"clip_id":0,"start_seconds":0,"end_seconds":2,"duration_seconds":2}]
        with patch.object(clips,"OpenAI",return_value=client):
            clips._generate(v,r/"cache",out,intervals,{"video_metadata":{"timestamp_origin":0}},"prompt",config,"test")
        record=json.loads((out/"clip_000000.json").read_text())
        self.assertEqual(record["retry_policy_start"],3)
        self.assertEqual(record["attempts"][0]["repetition_penalty"],1.2)

    def test_one_entry_orchestration(self):
        r,v,s,client=self.fixture()
        base=r/"cache"/v.stem;base.mkdir(parents=True)
        seg=base/"segmentation";seg.mkdir()
        variant=seg/"variants/test";variant.mkdir(parents=True)
        manifest=json.loads((s/"manifest.json").read_text())
        manifest.update(config_id="test",variant_dir=str(variant))
        for name,data in [("manifest.json",manifest),("events.json",[]),("shots.json",[]),("clip_intervals.json",[])]:
            (variant/name).write_text(json.dumps(data))
        (seg/"manifest.json").write_text(json.dumps(manifest))
        def fake_clips(video,root):
            (base/"clips_original_prompt").mkdir()
            (base/"clip_memory.json").write_text(json.dumps([{"caption":"fine"}]))
        def fake_events(video,root,segmentation,cache):
            (cache/"event_memory.json").write_text(json.dumps([{"caption":"coarse"}]))
        with patch.object(pipeline.subprocess,"run"),patch.object(pipeline,"ensure_service"), \
             patch.object(pipeline,"generate_clips",side_effect=fake_clips), \
             patch.object(pipeline,"generate_events",side_effect=fake_events):
            result=pipeline.run(v,r,max_event_seconds=120)
        self.assertEqual(result["event_count"],1);self.assertEqual(result["clip_count"],1)
        timing=json.loads(Path(result["stage_timings"]).read_text())
        self.assertEqual(timing["state"],"complete")
        self.assertEqual(set(timing["stages"]),{"segmentation","local_service","clip_memory","event_memory"})
        self.assertLessEqual(sum(x["elapsed_seconds"] for x in timing["stages"].values()),result["elapsed_seconds"])
        self.assertEqual(timing["stages"]["clip_memory"]["state"],"complete")

        self.assertTrue((Path(result["cache_dir"])/"clips_original_prompt").is_symlink())
        self.assertEqual(json.loads((base/"offline_pipeline_status.json").read_text())["state"],"complete")

if __name__=="__main__":unittest.main()

