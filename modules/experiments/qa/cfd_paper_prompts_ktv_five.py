"""Five KTV videos with paper Table24/25 prompts; keep semantic QA and scope guards."""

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

import csv,hashlib,json,os,subprocess,sys,time
from pathlib import Path
ROOT=Path(str(project_root()))
BASE=project_join(ROOT, "outputs/videomme")
POINTER=BASE/"latest_paper_prompts_ktv_five.json"
CONDITION="ktv_paper_prompts"
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
 t=p.with_suffix(p.suffix+".tmp");t.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding="utf-8");t.replace(p)
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def memories(cache):
 c=Path(cache)
 return {str(f.relative_to(c)):digest(f) for pat in ["clips_original_prompt/clip_*.json","events_original_prompt/event_*.json"] for f in sorted(c.glob(pat))}
def prepare():
 from cfd_pipeline import normalize_template,fill_template
 from cfd_paper_router_test import clean_copy,FORMAT_ONLY
 baseline=Path(read(BASE/"latest_semantic_option_retest.json")["output_dir"])
 if read(baseline/"status.json")["state"]!="complete":raise RuntimeError("Baseline incomplete")
 original=read(baseline/"experiment.json")
 route=normalize_template(clean_copy((project_join(ROOT, "prompt/route_prompt.txt")).read_text(encoding="utf-8")))
 localize=normalize_template((project_join(ROOT, "prompt/localization_prompt_original.txt")).read_text(encoding="utf-8"))
 fill_template(route,{"{start}":0,"{end}":1,"{Event Memory}":"memory","{Reason}":"gap","{Question and Options}":"question"})
 fill_template(localize,{"{video length}":1,"{Current Memory List (Time Period + Content Description)}":"memory","{Question and Options}":"question","{Already Searched Time Periods}":"[]"})
 out=BASE/("paper_prompts_ktv_five_"+str(time.time_ns()));out.mkdir();(out/"prompt").mkdir()
 (out/"prompt/router_prompt_original.txt").write_text(route,encoding="utf-8")
 (out/"prompt/localization_prompt_original.txt").write_text(localize,encoding="utf-8")
 (out/"prompt/answer_prompt_original.txt").write_bytes((project_join(ROOT, "prompt/answer_prompt_original.txt")).read_bytes())
 indices={}
 for vid in original["video_ids"]:
  old=baseline/"videos"/vid;cfg=read(old/"config.json");index=cfg["indexes"]["ktv_scope_guard"]
  cfg["indexes"]={CONDITION:index};cfg["scope_guard_conditions"]=[CONDITION]
  cfg["condition_order"]="KTV only, three official questions in original order"
  cfg["test_purpose"]="Original Table24 localization and Table25 router, format-only routing system; same KTV memories and semantic-option answering as previous five-video run."
  qs=read(old/"questions.json")
  if len(qs)!=3 or any("answer" in q for q in qs):raise RuntimeError("Unexpected questions")
  d=out/"videos"/vid;d.mkdir(parents=True);write(d/"config.json",cfg);write(d/"questions.json",qs)
  indices[vid]={"cache_dir":index["cache_dir"],"sha256":memories(index["cache_dir"])}
 meta={"video_ids":original["video_ids"],"baseline":str(baseline),"memories":indices,
   "changed":["Table24 original localization","Table25 original router","router system restricted to JSON representation"],
   "unchanged":["KTV memory records","answer template body","semantic option policy","scope guard","online model","iteration and frame limits"],
   "route_system":FORMAT_ONLY,
   "prompt_hashes":{str(f.relative_to(out)):digest(f) for f in (out/"prompt").glob("*.txt")},
   "source_hashes":{n:digest(project_join(ROOT, n)) for n in ["cfd_pipeline.py","cfd_json_output.py","cfd_evidence_scope.py","cfd_semantic_option_retest.py","cfd_paper_router_test.py","cfd_memory_qa_compare.py",Path(__file__).name]},
   "limitations":["Historical baseline compared with a new stochastic run, not a simultaneous controlled A/B.",
       "Localization and router prompts changed together; their effects cannot be isolated.",
       "Additional semantic-answer, scope-check and output-format rules remain; this is not the fully original CFD configuration."],
   "key_saved_to_disk":False}
 write(out/"experiment.json",meta);write(out/"status.json",{"state":"prepared","completed":0,"total":5})
 return out
def verify(out):
 meta=read(out/"experiment.json")
 for n,h in meta["source_hashes"].items():
  if digest(project_join(ROOT, n))!=h:raise RuntimeError("Source changed: "+n)
 for n,h in meta["prompt_hashes"].items():
  if digest(out/n)!=h:raise RuntimeError("Prompt snapshot changed")
 if digest(project_join(ROOT, "prompt/answer_prompt_original.txt"))!=meta["prompt_hashes"]["prompt/answer_prompt_original.txt"]:
  raise RuntimeError("Answer prompt changed")
 for vid,r in meta["memories"].items():
  if memories(r["cache_dir"])!=r["sha256"]:raise RuntimeError("Memory changed: "+vid)
 return meta
def compare(out,meta):
 from cfd_paper_router_test import details
 totals={"tested":0,"before_correct":0,"after_correct":0,"before_confident":0,"after_confident":0,
   "before_confident_correct":0,"after_confident_correct":0,"after_errors":0,
   "before_tokens":0,"after_tokens":0,"before_seconds":0,"after_seconds":0,
   "before_triggered_questions":0,"after_triggered_questions":0,
   "before_visual_answer_calls":0,"after_visual_answer_calls":0}
 videos=[]
 for vid in meta["video_ids"]:
  olddir=Path(meta["baseline"])/"videos"/vid;newdir=out/"videos"/vid
  old=read(olddir/"evaluation.json")["conditions"]["ktv_scope_guard"]
  new=read(newdir/"evaluation.json")["conditions"][CONDITION]
  previous={r["question_id"]:r for r in old["rows"]};rows=[]
  for row in new["rows"]:
   qid=row["question_id"];bd=details(olddir,"ktv_scope_guard",qid);nd=details(newdir,CONDITION,qid)
   if nd["prompt_sources"]["localization"]!="user_provided_original" or nd["prompt_sources"]["router"]!="user_provided_original":
    raise RuntimeError("Original prompts not loaded")
   if nd["prompt_sha256"]["localization"]!=meta["prompt_hashes"]["prompt/localization_prompt_original.txt"]:
    raise RuntimeError("Actual localization prompt mismatch")
   if nd["prompt_sha256"]["router"]!=meta["prompt_hashes"]["prompt/router_prompt_original.txt"]:
    raise RuntimeError("Actual router prompt mismatch")
   rows.append({"question_id":qid,"before":previous[qid],"after":row,"before_visual":bd,"after_visual":nd})
  entry={"videoID":vid,"tested":new["tested"],"before_correct":old["correct"],"after_correct":new["correct"],
   "before_confident":sum(r["confidence"] is True for r in old["rows"]),
   "after_confident":sum(r["confidence"] is True for r in new["rows"]),
   "before_confident_correct":sum(r["confidence"] is True and r["correct"] for r in old["rows"]),
   "after_confident_correct":sum(r["confidence"] is True and r["correct"] for r in new["rows"]),
   "after_errors":new["errors"],"before_tokens":old["token_usage"]["total_tokens"],"after_tokens":new["token_usage"]["total_tokens"],
   "before_seconds":old["question_seconds"],"after_seconds":new["question_seconds"],
   "before_triggered_questions":sum(r["before_visual"]["frames_extracted"]>0 for r in rows),
   "after_triggered_questions":sum(r["after_visual"]["frames_extracted"]>0 for r in rows),
   "before_visual_answer_calls":sum(r["before_visual"]["visual_answer_calls"] for r in rows),
   "after_visual_answer_calls":sum(r["after_visual"]["visual_answer_calls"] for r in rows),"rows":rows}
  videos.append(entry)
  for k in totals:totals[k]+=entry[k]
  print("RESULT",json.dumps(entry,ensure_ascii=False),flush=True)
 totals["before_accuracy"]=totals["before_correct"]/totals["tested"]
 totals["after_accuracy"]=totals["after_correct"]/totals["tested"]
 result={"totals":totals,"videos":videos,"limitations":meta["limitations"]}
 write(out/"comparison.json",result)
 with (out/"summary.csv").open("w",encoding="utf-8-sig",newline="") as f:
  fields=[k for k in videos[0] if k!="rows"];w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
  w.writerows([{k:v[k] for k in fields} for v in videos])
 return result
def worker(out):
 meta=verify(out)
 from cfd_paper_router_test import install_profile
 install_profile(out)
 from cfd_memory_qa_compare import worker as qa_worker
 start=time.perf_counter()
 try:
  for i,vid in enumerate(meta["video_ids"]):
   write(out/"status.json",{"state":"running","videoID":vid,"completed":i,"total":len(meta["video_ids"]),"elapsed_seconds":time.perf_counter()-start})
   print(f"[{i+1}/{len(meta['video_ids'])}] "+vid,flush=True);qa_worker(out/"videos"/vid)
  result=compare(out,meta);verify(out)
  write(out/"status.json",{"state":"complete","completed":len(meta["video_ids"]),"elapsed_seconds":time.perf_counter()-start,"totals":result["totals"]})
  print("COMPLETE",json.dumps(result["totals"],ensure_ascii=False),flush=True)
 except Exception as exc:
  write(out/"status.json",{"state":"error","message":str(exc),"error_type":type(exc).__name__});raise
def launch(key):
 if not isinstance(key,str) or not key.strip():raise ValueError("Missing private API key")
 if POINTER.exists():
  old=read(POINTER);cmd=Path("/proc")/str(old["pid"])/"cmdline"
  if cmd.exists() and b"cfd_paper_prompts_ktv_five.py" in cmd.read_bytes():raise RuntimeError("Test already running")
 out=prepare();env=dict(os.environ);env["DEEPSEEK_API_KEY"]=key
 with (out/"worker.log").open("w",encoding="utf-8") as log:
  proc=subprocess.Popen([str(runtime_python()),"-u",str(Path(__file__)),"worker",str(out)],cwd=ROOT,env=env,
   stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 job={"pid":proc.pid,"output_dir":str(out),"key_saved_to_disk":False};write(POINTER,job);print("Original localization/router, five KTV videos:",json.dumps(job));return job
if __name__=="__main__":
 if len(sys.argv)==3 and sys.argv[1]=="worker":worker(Path(sys.argv[2]))
 else:raise SystemExit("Notebook: cfd_paper_prompts_ktv_five.launch(_deepseek_key)")
