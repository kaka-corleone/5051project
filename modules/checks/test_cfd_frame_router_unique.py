from pathlib import Path
import sys,unittest
ROOT=next(p for p in Path(__file__).resolve().parents if (p/"project_paths.py").is_file())
sys.path.insert(0,str(ROOT))
from project_paths import bootstrap
bootstrap()
from cfd_pipeline import CFDPipeline,Config
from cfd_frame_router import FrameRouterConfig,query_hash
from cfd_frame_router_unique import with_unique_frame_router,frame_key,load_unique_prompt
from cfd_json_output import JSONConstrainedClient
from test_cfd_pipeline import PipelineTests,FakeClient,answer,route as decision
Q="Question?";OPTIONS={"A":"One","B":"Two"}
def route(n):return dict(query_sha256=query_hash(Q,OPTIONS),frames=n,route="high" if n==16 else "mid",evidence_anchor="visual_local")
class UniqueFrameTests(unittest.TestCase):
 def make(self,outputs,count=3,wrapped=False,enabled=True):
  old,_=PipelineTests.make_pipeline(self,[],count=count)
  raw=FakeClient(outputs);client=JSONConstrainedClient(raw,retries=0) if wrapped else raw
  decoded=[]
  def frames(video,event,config):
   decoded.append((event["event_id"],config.frames_per_event))
   return [{"timestamp":event["start_seconds"]+i,"data_url":"data:image/jpeg;base64,TEST"} for i in range(config.frames_per_event)]
  p=with_unique_frame_router(CFDPipeline)(client,"mock",old.video_path,old.video_path.parent,old.video_path.parent/"prompt",old.video_path.parent/"unique",
    config=Config(),frame_extractor=frames,progress=lambda _:None,
    frame_router=FrameRouterConfig(enabled=enabled,continue_text_after_image_budget=True))
  return p,raw,decoded,old
 def test_sixteen_unique_survives_repeated_localization_and_clip(self):
  seq=[answer(),{"event_id":0},answer(),decision(True),answer(),
       {"event_id":1},answer(),decision(True),answer(True)]
  p,c,decoded,_=self.make(seq)
  r=p.run(Q,OPTIONS,route(16));f=r["frame_router"]
  self.assertEqual(decoded,[(0,8),(1,8)])
  self.assertEqual(r["frames_extracted"],16)
  self.assertEqual(r["frames_submitted"],40) # 8 visual +8 localization +8 clip +16 visual
  self.assertEqual((f["unique_frames_reserved"],f["image_submissions_reserved"],f["repeated_image_submissions"]),(16,40,24))
  self.assertEqual(r["termination"],"visual_confident")
 def test_exhausted_eight_retains_W_and_can_answer_next_clip(self):
  seq=[answer(),{"event_id":0},answer(),decision(True),answer(),{"event_id":1},answer(True)]
  p,c,decoded,_=self.make(seq);r=p.run(Q,OPTIONS,route(8))
  self.assertEqual(decoded,[(0,8)]);self.assertEqual(r["frames_submitted"],24)
  self.assertEqual(r["frame_router"]["unique_frames_reserved"],8)
  self.assertEqual(r["termination"],"clip_confident")
 def test_exhausted_text_search_and_fallback_still_bounded(self):
  seq=[answer(),{"event_id":0},answer(),decision(True),answer(),{"event_id":1},answer(),answer(),answer(False,True)]
  p,c,decoded,_=self.make(seq);r=p.run(Q,OPTIONS,route(4))
  self.assertEqual(decoded,[(0,4)])
  self.assertEqual(r["iterations"],3);self.assertEqual(r["termination"],"budget_fallback")
  self.assertEqual(r["frame_router"]["unique_frames_reserved"],4)
  self.assertEqual(r["frames_submitted"],12)
 def test_schema_retry_same_images_has_no_new_charge(self):
  bad=answer(True);bad["Answer"]="Z"
  seq=[answer(),{"event_id":0},answer(),decision(True),bad,answer(True)]
  p,c,decoded,_=self.make(seq,wrapped=True)
  r=p.run(Q,OPTIONS,route(8))
  self.assertEqual(r["termination"],"visual_confident")
  self.assertEqual(r["frame_router"]["unique_frames_reserved"],8)
  self.assertEqual(r["frames_submitted"],16)
  self.assertEqual(sum(a["images_submitted"] for a in p.client.format_attempts),16)
 def test_known_frames_admitted_after_budget_full_and_new_rejected(self):
  p,_,_,_=self.make([]);p._active=route(2)
  frames=[{"timestamp":x} for x in [0,1,1,2]]
  admitted,new=p._admit(frames);self.assertEqual([f["timestamp"] for f in admitted],[0,1,1])
  p._seen.update(new);admitted,new=p._admit([{"timestamp":x} for x in [2,0,1]])
  self.assertEqual([f["timestamp"] for f in admitted],[0,1]);self.assertFalse(new)
 def test_reset_between_questions(self):
  seq=[answer(),{"event_id":0},answer(),decision(True),answer(True)]*2
  p,_,_,_=self.make(seq);a=p.run(Q,OPTIONS,route(4));b=p.run(Q,OPTIONS,route(8))
  self.assertEqual(a["frame_router"]["unique_frames_reserved"],4)
  self.assertEqual(b["frame_router"]["unique_frames_reserved"],8);self.assertIsNone(p._active)
 def test_disabled_matches_original_requests(self):
  seq=[answer(),answer(),decision(True),answer(True)]
  p,c,_,old=self.make(seq,count=1,enabled=False);old.client=FakeClient(seq);old.frame_extractor=p._original_extractor
  a=old.run(Q,OPTIONS);b=p.run(Q,OPTIONS)
  self.assertEqual(old.client.requests,c.requests);self.assertEqual(a["answer"],b["answer"])
  self.assertNotIn("frame_router",b)
 def test_early_confident_answer_does_not_force_images(self):
  p,c,decoded,_=self.make([answer(True)]);r=p.run(Q,OPTIONS,route(16))
  self.assertFalse(decoded);self.assertEqual(r["frame_router"]["unique_frames_reserved"],0)
 def test_keys_and_scoring_prompt(self):
  self.assertEqual(frame_key({"timestamp":0}),frame_key({"timestamp":0.0}))
  for v in [True,-1,float("nan"),float("inf"),None]:
   with self.assertRaises(ValueError):frame_key({"timestamp":v})
  prompt=load_unique_prompt(ROOT)
  self.assertIn("Resubmitting",prompt);self.assertNotIn("image-submission",prompt)
if __name__=="__main__":unittest.main()
