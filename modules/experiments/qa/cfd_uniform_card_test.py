"""Uniform 1FPS card-magic control using identical source candidate pixels and intervals."""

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

import hashlib,json,os,shutil,subprocess,sys,time
from pathlib import Path
ROOT=Path(str(project_root()))
BASE=project_join(ROOT, "outputs/videomme")
POINTER=BASE/"latest_uniform_card_test.json"
VID="Cb91B0wZYLE"
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
 t=p.with_suffix(p.suffix+".tmp");t.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding="utf-8");t.replace(p)
def prepare():
 import numpy as np
 batch=Path(read(BASE/"latest_batch_ktv_job.json")["output_dir"])
 source=sorted((batch/"videos"/VID).glob("offline_*"))[-1]
 assert read(source/"status.json")["state"]=="complete"
 original=source/"offline_project/cache"/VID
 semantic=Path(read(BASE/"latest_semantic_option_retest.json")["output_dir"])
 assert read(semantic/"status.json")["state"]=="complete"
 out=BASE/("uniform_card_"+str(time.time_ns()));out.mkdir()
 iso=out/"offline_project";iso.mkdir()
 for name in ["tools","models"]:(iso/name).symlink_to(project_join(ROOT, name),target_is_directory=True)
 shutil.copytree(source/"offline_project/prompt",iso/"prompt")
 cache=iso/"cache"/VID;cache.mkdir(parents=True)
 shutil.copytree(original/"segmentation",cache/"segmentation")
 shutil.copy2(original/"ktv_timestamps.npy",cache/"ktv_timestamps.npy")
 (cache/"ktv_candidates").symlink_to(original/"ktv_candidates",target_is_directory=True)
 ts=np.load(cache/"ktv_timestamps.npy")
 selection_counts={}
 for kind,name in [("clip","clip_intervals.json"),("event","events.json")]:
  intervals=read(cache/"segmentation"/name);folder=cache/"ktv_index"/(kind+"s_original_prompt");folder.mkdir(parents=True)
  for r in intervals:
   ids=np.flatnonzero((ts>=r["start_seconds"])&(ts<r["end_seconds"])).tolist()
   if not ids:raise ValueError("Empty interval")
   write(folder/f"_selection_{r[kind+'_id']:04d}.json",
     {**r,"candidate_count":len(ids),"budget":len(ids),"selected_global_indices":ids,"selected_timestamps":ts[ids].tolist(),"sampling_method":"uniform_1fps"})
  selection_counts[kind]={"records":len(intervals),"frames_total":sum(read(f)["candidate_count"] for f in folder.glob("_selection_*.json"))}
 cfg=read(source/"config.json")
 cfg.update(sampling="All original global 1FPS candidates, chronological order; no KTV",
    clip_budget="all 1FPS frames in interval",event_budget="all 1FPS frames in interval",
    cloud_calls=False,online_fallback=False,segmentation_cache_reused=True,
    candidate_cache_reused=True,caption_cache_reused=False,feature_extraction=False,
    comparison_source=str(source),scope="Sampling control: same intervals, global 1FPS candidate pixels, prompts, JPEG encoding and decoder policy. Reuses preprocessing; only memory generation is timed.")
 write(out/"config.json",cfg)
 engine=(project_join(ROOT, "cfd_ktv_offline.py")).read_text(encoding="utf-8")
 marker="'sampling_method':'ktv_dinov2_kmeans'"
 if engine.count(marker)!=2:raise RuntimeError("Unexpected offline engine metadata")
 engine=engine.replace(marker,"'sampling_method':'uniform_1fps'")
 (out/"uniform_engine.py").write_text(engine,encoding="utf-8")
 qa=out/"qa";qa.mkdir()
 qcfg=read(semantic/"videos"/VID/"config.json")
 qcfg["indexes"]={"ktv_scope_guard":{"cache_dir":str(cache/"ktv_index")}}
 qcfg["test_purpose"]="Same card-magic questions and semantic-option QA; compare KTV eight representatives with full uniform 1FPS memories."
 write(qa/"config.json",qcfg)
 questions=read(semantic/"videos"/VID/"questions.json")
 assert len(questions)==3 and all("answer" not in q for q in questions)
 write(qa/"questions.json",questions)
 write(out/"status.json",{"state":"prepared","stage":"resume_cache_validation"})
 write(out/"all_caption_attempts.json",[])
 write(out/"control.json",{"baseline_ktv_qa":str(semantic/"videos"/VID/"evaluation.json"),
    "baseline_strict_qa":str(batch/"videos"/VID/"report.json"),"source_offline":str(source),
    "selection_counts":selection_counts,"semantic_policy_source":str(project_join(ROOT, "cfd_semantic_option_retest.py")),
    "source_hashes":{n:hashlib.sha256((project_join(ROOT, n)).read_bytes()).hexdigest() for n in ["cfd_pipeline.py","cfd_json_output.py","cfd_evidence_scope.py","cfd_semantic_option_retest.py","cfd_ktv_offline.py"]},
    "limitations":["One video, three questions, one new stochastic QA run.",
    "Frame selection method and frame count both change: this is KTV8 versus full 1FPS, not a pure equal-frame-count KTV comparison.",
    "Offline time excludes reused segmentation and candidate frame extraction. Local model service already warm.",
    "No audio or external subtitles; no cloud caption fallback."]})
 return out
def offline(out):
 import runpy
 ns=runpy.run_path(str(out/"uniform_engine.py"),run_name="uniform_control_engine")
 ns["run"](out,resume=True)
def qa(out):
 deadline=time.monotonic()+14400
 print("Waiting for uniform 1FPS memories",flush=True)
 while time.monotonic()<deadline:
  state=read(out/"status.json") if (out/"status.json").exists() else {}
  if state.get("state")=="complete" and (out/"summary.json").exists():break
  if state.get("state")=="error":raise RuntimeError("Offline failed: "+state.get("message",""))
  time.sleep(3)
 else:raise TimeoutError("Offline wait timeout")
 import cfd_evidence_scope
 from cfd_semantic_option_retest import rewrite
 Original=cfd_evidence_scope.ScopeGuardPipeline
 class SemanticScopePipeline(Original):
  def _call(self,role,prompt,state,frames=()):
   updated=rewrite(role,prompt)
   if updated!=prompt:state["trace"].append({"role":"semantic_option_policy_applied","target_role":role})
   return super()._call(role,updated,state,frames)
 cfd_evidence_scope.ScopeGuardPipeline=SemanticScopePipeline
 from cfd_memory_qa_compare import worker
 worker(out/"qa")
 c=read(out/"control.json")
 previous=read(c["baseline_ktv_qa"])["conditions"]["ktv_scope_guard"]
 now=read(out/"qa/evaluation.json")["conditions"]["ktv_scope_guard"]
 off=read(out/"summary.json")
 report={"videoID":VID,"uniform":now,"ktv_semantic_baseline":previous,
   "uniform_offline_seconds":off["performance"]["elapsed_seconds"],
   "uniform_offline_stage_timings":off["performance"]["by_stage"],
   "uniform_offline_requests":off["requests"],"uniform_gpu":off["performance"]["overall_gpu"],
   "selection_counts":c["selection_counts"],"limitations":c["limitations"]}
 write(out/"comparison.json",report)
 print("COMPARISON",json.dumps(report,ensure_ascii=False),flush=True)
def launch_qa(key):
 if not isinstance(key,str) or not key.strip():raise ValueError("Missing private API key")
 job=read(POINTER);out=Path(job["output_dir"])
 if (out/"comparison.json").exists():raise RuntimeError("Completed; preserve results")
 f=out/"qa_job.json"
 if f.exists():
  old=read(f);cmd=Path("/proc")/str(old["pid"])/"cmdline"
  if cmd.exists() and b"cfd_uniform_card_test.py" in cmd.read_bytes():raise RuntimeError("QA already queued")
 env=dict(os.environ);env["DEEPSEEK_API_KEY"]=key
 with (out/"qa/worker.log").open("a",encoding="utf-8") as log:
  proc=subprocess.Popen([str(runtime_python()),"-u",str(Path(__file__)),"qa",str(out)],cwd=ROOT,
   env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 j={"pid":proc.pid,"output_dir":str(out),"key_saved_to_disk":False};write(f,j);print("Uniform-card QA queued:",json.dumps(j));return j
def launch_offline():
 if POINTER.exists():
  old=read(POINTER);cmd=Path("/proc")/str(old["pid"])/"cmdline"
  if cmd.exists() and b"cfd_uniform_card_test.py" in cmd.read_bytes():raise RuntimeError("Offline already running")
 out=prepare()
 env=dict(os.environ);env.pop("DEEPSEEK_API_KEY",None)
 with (out/"worker.log").open("w",encoding="utf-8") as log:
  proc=subprocess.Popen([str(runtime_python()),"-u",str(Path(__file__)),"offline",str(out)],cwd=ROOT,
   env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 j={"pid":proc.pid,"output_dir":str(out),"videoID":VID,"started_at_unix":time.time(),"online_fallback":False};write(POINTER,j);print(json.dumps(j));return j
if __name__=="__main__":
 if len(sys.argv)==3 and sys.argv[1] in {"offline","qa"}:globals()[sys.argv[1]](Path(sys.argv[2]))
 else:raise SystemExit("Use launch_offline() then launch_qa(private_key) in the notebook")
