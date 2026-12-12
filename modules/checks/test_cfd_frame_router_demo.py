from pathlib import Path
import sys,json,unittest,contextlib,io
from unittest.mock import patch
ROOT=next(p for p in Path(__file__).resolve().parents if (p/"project_paths.py").is_file())
sys.path.insert(0,str(ROOT))
from project_paths import bootstrap
bootstrap()
from cfd_frame_router_demo import prepare_routes,select_route
from cfd_frame_router import query_hash
from cfd_pipeline import CFDPipeline
import test_cfd_pipeline as fixtures
def score():return dict(policy="DEFAULT_8F",priority_48=.3,priority_96=.6,confidence=.8,evidence_anchor="visual_local",rationale="fixture")
class DemoTests(unittest.TestCase):
 def test_batch_quota_and_singleton(self):
  def fake(client,model,prompt,qid,q,opts,sink):
   row=dict(question_id=qid,query_sha256=query_hash(q,opts),score=score())
   if sink:sink(row)
   return row
  for n in (1,18):
   qs=[dict(question_id=str(i),question=f"Question {i}?",options={"A":"One","B":"Two"}) for i in range(n)]
   with patch("cfd_frame_router_demo.score_question",side_effect=fake) as call:
    allocation=prepare_routes(None,"mock",ROOT,qs)
   self.assertEqual(call.call_count,n)
   self.assertEqual(sum(r["frames"] for r in allocation["routes"]),8*n)
   if n==1:self.assertEqual(allocation["routes"][0]["frames"],8)
 def test_invalid_batch_has_zero_calls(self):
  with patch("cfd_frame_router_demo.score_question") as call:
   with self.assertRaises(ValueError):prepare_routes(None,"mock",ROOT,[dict(question_id="x",question="Q",options={"A":"One"})]*2)
   call.assert_not_called()
 def test_question_must_match(self):
  with self.assertRaises(ValueError):select_route({"routes":[]},"Q",{"A":"One"})
 def test_real_demo_cell_with_switch_off_and_on(self):
  nb=json.loads((ROOT/"CFD_demo.ipynb").read_text())
  code="".join(next(c["source"] for c in nb["cells"] if c["cell_type"]=="code" and 'QA_DIR = RUN_DIR / "qa"' in "".join(c["source"])))
  class Monitor:
   def __init__(self,*args):pass
   def start(self):return self
   def span(self,*args):return contextlib.nullcontext()
   def close(self):return {}
  for enabled in (False,True):
   p,_=fixtures.PipelineTests.make_pipeline(self,[],count=1)
   run=p.video_path.parent
   (run/"offline_index.json").write_text(json.dumps(dict(video=str(p.video_path),cache_dir=str(run))))
   (run/"status.json").write_text(json.dumps({"state":"complete"}))
   raw=fixtures.FakeClient(([score()] if enabled else [])+[fixtures.answer(True)])
   raw.close=lambda:None
   import datetime,time
   namespace=dict(ROOT=ROOT,RUN_DIR=run,QUESTION="Question?",OPTIONS={"A":"One","B":"Two"},
                  USE_FR=enabled,FR_QUESTIONS=None,USE_ASR=False,json=json,datetime=datetime.datetime,time=time)
   # Run dir must be beneath ROOT for the demo's portable relative-path display.
   namespace["ROOT"]=run
   with patch("openai.OpenAI",return_value=raw),patch("getpass.getpass",return_value="fixture"),patch("cfd_original_answer_ktv_five.install",return_value=CFDPipeline),patch("cfd_run_monitor.RunMonitor",Monitor):
    if enabled:
     with patch("cfd_frame_router_demo.prepare_routes",wraps=lambda *a,**kw: prepare_routes(a[0],a[1],ROOT,a[3],**kw)):
      with contextlib.redirect_stdout(io.StringIO()):exec(compile(code,"CFD_demo.ipynb:qa","exec"),namespace)
    else:
     with contextlib.redirect_stdout(io.StringIO()):exec(compile(code,"CFD_demo.ipynb:qa","exec"),namespace)
   self.assertEqual(len(raw.requests),2 if enabled else 1)
   record=namespace["result"]
   self.assertEqual("frame_router" in record,enabled)
   if enabled:self.assertEqual(record["frame_router"]["unique_frame_ceiling"],8)
   usage=json.loads((namespace["QA_DIR"]/"token_usage.json").read_text())
   self.assertEqual(usage["total"]["overall"]["api_responses"],2 if enabled else 1)
if __name__=="__main__":unittest.main()
