"""ASR cache integrity, audio alignment, and integration regressions; no GPU/API needed."""
from pathlib import Path
import sys
ROOT=next(p for p in Path(__file__).resolve().parents if (p/"project_paths.py").is_file())
sys.path.insert(0,str(ROOT))
from project_paths import bootstrap
bootstrap()
import json,tempfile,subprocess,unittest,wave
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
import cfd_asr
from cfd_asr_memory import ASRMemory
from cfd_pipeline import CFDPipeline,Config
from test_cfd_pipeline import FakeClient,answer

class ASRIntegrationTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory(prefix="cfd-asr-check-")
        self.addCleanup(temporary.cleanup);self.root=Path(temporary.name)
        self.video=self.root/"video.mp4";self.video.write_bytes(b"fake-video")
        for folder in ["events_original_prompt","clips_original_prompt","prompt"]:
            (self.root/folder).mkdir()
        for n in range(2):
            common={"start_seconds":n*100.,"end_seconds":(n+1)*100.,"caption":"People in room","video":str(self.video)}
            (self.root/"events_original_prompt"/f"event_{n}.json").write_text(json.dumps({**common,"event_id":n}))
            (self.root/"clips_original_prompt"/f"clip_{n}.json").write_text(json.dumps(common))
        (self.root/"prompt/answer_prompt_original.txt").write_text("{Current Memory List (Time Period + Content Description)}\n{Question and Options}")
        self.transcript=self.root/"transcript.json"
        self.write_transcript([{"id":0,"start":150.,"end":152.,"text":"I'm sorry. You saved my life."}])

    def write_transcript(self,segments):
        st=self.video.stat()
        self.transcript.write_text(json.dumps({"schema_version":1,"state":"complete",
            "video":{"path":str(self.video),"size_bytes":st.st_size,"mtime_ns":st.st_mtime_ns,"duration_seconds":200},
            "audio_present":True,"segments":segments}))
    def pipeline(self,outputs,**kwargs):
        client=FakeClient(outputs)
        pipeline=CFDPipeline(client,"mock",self.video,self.root,self.root/"prompt",self.root/"queries",
            config=Config(**kwargs),progress=lambda s:None)
        return pipeline,client
    def test_disabled_never_opens_cache_and_preserves_request(self):
        first,c1=self.pipeline([answer(True)])
        first.run("A question?",{"A":"option","B":"other"})
        with patch("cfd_asr_memory.ASRMemory",side_effect=AssertionError("Disabled ASR must not load")):
            second,c2=self.pipeline([answer(True)],asr_transcript_path="/missing/file")
            record=second.run("A question?",{"A":"option","B":"other"})
        self.assertEqual(c1.requests,c2.requests)
        self.assertNotIn("asr_source",record)
    def test_model_selected_event_reads_speech_without_keyword_match(self):
        final=answer(True);final["Time Period"]=[[150,152]]
        pipeline,client=self.pipeline([answer(False),{"event_id":1,"Reason":"people"},final],
            asr_enabled=True,asr_transcript_path=str(self.transcript))
        with patch.object(pipeline.asr_memory,"retrieve",wraps=pipeline.asr_memory.retrieve) as retrieve:
            record=pipeline.run("Why does the person apologize?",{"A":"SECRET_OPTION_ONLY","B":"other"})
        self.assertEqual(record["termination"],"clip_confident")
        self.assertEqual(len(client.requests),3)
        first=client.requests[0]["messages"][-1]["content"][-1]["text"]
        last=client.requests[-1]["messages"][-1]["content"][-1]["text"]
        self.assertNotIn("I'm sorry",first)
        self.assertIn("I'm sorry. You saved my life.",last)
        self.assertTrue(all(call.args[0]=="Why does the person apologize?" for call in retrieve.call_args_list))
        self.assertEqual(record["asr_source"]["sha256"],pipeline.asr_memory.sha256)
        self.assertEqual(record["trace"][-2]["role"],"asr_evidence")
    def test_wrong_video_and_modified_source_rejected_before_API(self):
        another=self.root/"different.mp4";another.write_bytes(b"another")
        with self.assertRaisesRegex(ValueError,"different video"):ASRMemory(self.transcript,another)
        self.video.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError,"Video changed"):ASRMemory(self.transcript,self.video)
    def test_bad_and_incomplete_transcript_rejected(self):
        for segments in [[{"id":0,"start":float("nan"),"end":2,"text":"x"}],
                         [{"id":0,"start":0,"end":201,"text":"x"}],
                         [{"id":0,"start":0,"end":1,"text":"x"},{"id":0,"start":1,"end":2,"text":"y"}]]:
            self.write_transcript(segments)
            with self.assertRaises(ValueError):ASRMemory(self.transcript,self.video)
        data=json.loads(self.transcript.read_text());data["state"]="running";self.transcript.write_text(json.dumps(data))
        with self.assertRaises(ValueError):ASRMemory(self.transcript,self.video)
    def test_empty_audio_and_budget(self):
        self.write_transcript([])
        memory=ASRMemory(self.transcript,self.video)
        self.assertEqual(memory.context("speech",[])["block"],"")
        self.write_transcript([{"id":n,"start":float(n),"end":float(n+1),"text":"speech content "*10} for n in range(30)])
        memory=ASRMemory(self.transcript,self.video)
        context=memory.context("speech",[],max_characters=512)
        self.assertLessEqual(len(context["block"]),512)
        self.assertEqual(len(context["segments"]),1)
    def test_question_context_does_not_leak_between_runs(self):
        final=answer(True)
        pipeline,client=self.pipeline([final,final],asr_enabled=True,asr_transcript_path=str(self.transcript))
        one=pipeline.run("Who said sorry?",{"A":"yes","B":"no"})
        two=pipeline.run("Zebra?",{"A":"yes","B":"no"})
        self.assertIn("I'm sorry",client.requests[0]["messages"][-1]["content"][-1]["text"])
        self.assertNotIn("I'm sorry",client.requests[1]["messages"][-1]["content"][-1]["text"])
        self.assertNotEqual(one["asr_query"],two["asr_query"])
    def test_original_answer_adapter_can_add_audio_without_extra_guard(self):
        import cfd_pipeline,cfd_json_output
        from cfd_original_answer_ktv_five import install
        prompt=self.root/"prompt"
        (prompt/"localization_prompt_original.txt").write_text("{Current Memory List (Time Period + Content Description)} {Question and Options}")
        (prompt/"router_prompt_original.txt").write_text("router")
        before=cfd_pipeline.CFDPipeline;contract=cfd_json_output.ROUTER_CONTRACT
        try:
            Adapted=install(self.root)
            client=FakeClient([answer(True)])
            pipe=Adapted(client,"mock",self.video,self.root,prompt,self.root/"query",
                config=Config(asr_enabled=True,asr_transcript_path=str(self.transcript)),progress=lambda s:None)
            pipe.run("Who said sorry?",{"A":"yes","B":"no"})
            text=client.requests[0]["messages"][-1]["content"][-1]["text"]
            self.assertIn("<ASR_TRANSCRIPT>",text)
            self.assertNotIn("Evidence sufficiency guard",text)
        finally:cfd_pipeline.CFDPipeline=before;cfd_json_output.ROUTER_CONTRACT=contract
    def test_config_rejects_missing_cache_or_invalid_budgets(self):
        for kwargs in [{"asr_enabled":True},{"asr_enabled":"yes"},{"asr_max_characters":0},{"asr_global_windows":-1}]:
            with self.assertRaises(ValueError):Config(**kwargs)

class ASRAudioCacheTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="cfd-asr-audio-");self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        # These tests mock model execution; optional faster-whisper need not be installed.
        original_version = cfd_asr.importlib.metadata.version
        versions = patch.object(cfd_asr.importlib.metadata, "version",
            side_effect=lambda name: "mock-engine" if name == "faster-whisper" else original_version(name))
        versions.start(); self.addCleanup(versions.stop)
        self.video=self.root/"source.mp4";self.model=self.root/"model";self.model.mkdir()
        (self.model/"config.json").write_text("{}");(self.model/"model.bin").write_bytes(b"fake")
    def make_video(self,audio):
        args=["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","color=blue:s=32x32:r=25:d=2"]
        if audio:args+=["-itsoffset","0.5","-f","lavfi","-i","sine=frequency=1000:sample_rate=16000:duration=1","-map","0:v:0","-map","1:a:0","-c:a","aac"]
        args+=["-c:v","libx264","-pix_fmt","yuv420p","-t","2",str(self.video)]
        subprocess.run(args,check=True,capture_output=True)
    def test_alignment_preserves_delayed_audio(self):
        self.make_video(True);metadata=cfd_asr.media_info(self.video);audio=self.root/"audio.wav"
        cfd_asr.extract_audio(self.video,audio,metadata);pcm=cfd_asr.decode_pcm(audio)
        self.assertLess(float(np.sqrt(np.mean(pcm[:4000]**2))),.001)
        self.assertGreater(float(np.sqrt(np.mean(pcm[10000:15000]**2))),.01)
    def test_cache_reused_and_changed_input_does_not_overwrite(self):
        self.make_video(True);cache=self.root/"cache"
        fake=([{"id":0,"start":.5,"end":1.,"text":"spoken evidence"}],{"model_load_seconds":0,"transcribe_seconds":0})
        with patch.object(cfd_asr,"_transcribe",return_value=fake) as model:
            first=cfd_asr.generate_asr(self.video,cache,self.model)
            before=(cache/"transcript.json").read_bytes()
            second=cfd_asr.generate_asr(self.video,cache,self.model)
        self.assertFalse(first["cache_reused"]);self.assertTrue(second["cache_reused"]);self.assertEqual(model.call_count,1)
        self.video.write_bytes(self.video.read_bytes()+b"x")
        with self.assertRaisesRegex(ValueError,"different source/settings"):cfd_asr.generate_asr(self.video,cache,self.model)
        self.assertEqual((cache/"transcript.json").read_bytes(),before)
    def test_video_without_audio_never_loads_model(self):
        self.make_video(False)
        with patch.object(cfd_asr,"_transcribe",side_effect=AssertionError("No audio needs no model")):
            result=cfd_asr.generate_asr(self.video,self.root/"cache",self.model)
        self.assertFalse(result["audio_present"]);self.assertEqual(result["segments"],[])

if __name__=="__main__":unittest.main()
