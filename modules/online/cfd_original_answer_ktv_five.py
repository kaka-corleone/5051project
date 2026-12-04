"""Paper answer-prompt control on five fixed KTV memories; no semantic/scope additions."""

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

import ast,hashlib,json,os,subprocess,sys,time
from pathlib import Path
ROOT=Path(str(project_root()))
BASE=project_join(ROOT, "outputs/videomme")
POINTER=BASE/"latest_original_answer_ktv_five.json"
CONDITION="original_answer_ktv"
ANSWER_ROLES={"story_answer","clip_answer","visual_answer","fallback"}
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix(p.suffix+".tmp")
 t.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding="utf-8");t.replace(p)
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def memory_hashes(cache):
 c=Path(cache)
 return {str(f.relative_to(c)):digest(f) for pat in ["clips_original_prompt/clip_*.json","events_original_prompt/event_*.json"] for f in sorted(c.glob(pat))}
def added_guard():
 tree=ast.parse((project_join(ROOT, "cfd_pipeline.py")).read_text(encoding="utf-8"))
 matches=[n.value for n in ast.walk(tree) if isinstance(n,ast.Constant) and isinstance(n.value,str) and n.value.startswith("\nEvidence sufficiency guard (reproduction extension): ")]
 if len(matches)!=1:raise RuntimeError("Extra answer guard changed")
 return matches[0]
def prepare():
 from cfd_pipeline import normalize_template,fill_template
 previous=Path(read(BASE/"latest_paper_prompts_ktv_five.json")["output_dir"])
 if read(previous/"status.json")["state"]!="complete":raise RuntimeError("Previous comparison incomplete")
 old=read(previous/"experiment.json")
 out=BASE/("original_answer_ktv_five_"+str(time.time_ns()));out.mkdir();(out/"prompt").mkdir()
 for name in ["answer_prompt_original.txt","localization_prompt_original.txt","router_prompt_original.txt"]:
  src=previous/"prompt"/name
  (out/"prompt"/name).write_bytes(src.read_bytes())
 answer=normalize_template((out/"prompt/answer_prompt_original.txt").read_text(encoding="utf-8"))
 fill_template(answer,{"{Current Memory List (Time Period + Content Description)}":"memory","{Question and Options}":"question"})
 memories={}
 for vid in old["video_ids"]:
  d=out/"videos"/vid;d.mkdir(parents=True);before=previous/"videos"/vid
  cfg=read(before/"config.json");index=next(iter(cfg["indexes"].values()))
  cfg.update(indexes={CONDITION:index},scope_guard_conditions=[],force_both_memory_tracks=False,
     semantic_option_policy=False,scope_guard_enabled=False,extra_evidence_guard=False,
     answer_loop_counters_in_normal_prompt=False,question_count=3,
     test_purpose="Use Table23 answer prompt with no added semantic/evidence guards or scope checking; retain Table24/25 prompts, JSON validation, bounded retries and final forced-choice adapter.")
  qs=read(before/"questions.json");assert len(qs)==3 and all("answer" not in q for q in qs)
  write(d/"config.json",cfg);write(d/"questions.json",qs)
  memories[vid]={"cache_dir":index["cache_dir"],"sha256":memory_hashes(index["cache_dir"])}
 meta={"video_ids":old["video_ids"],"baseline":str(previous),"memories":memories,
   "changes":["Disable semantic-option rewriting","Disable scope classifier and evidence-scope auditor",
       "Remove reproduction-added evidence sufficiency guard","Remove loop-counter instructions from normal answer prompts"],
   "retained_adapters":["JSON representation and schema validation","at most one validation correction",
       "visual-evidence usage instructions on frame-answer stages","final forced-choice instruction at budget exhaustion"],
   "unchanged":["KTV memories","online model","paper Table24 localization","paper Table25 router","format-only router system",
       "iteration/frame budgets","question time normalization","offline captions and sampling"],
   "prompt_sha256":{str(f.relative_to(out)):digest(f) for f in (out/"prompt").glob("*.txt")},
   "source_sha256":{n:digest(project_join(ROOT, n)) for n in ["cfd_pipeline.py","cfd_json_output.py","cfd_memory_qa_compare.py","cfd_paper_router_test.py",Path(__file__).name]},
   "baseline_config_note":"Latest 9/15 paper-localizer/router run with semantic-answer policy and scope guard.",
   "limitations":["One new stochastic run compared with a historical run; changes to extra answer instructions are bundled.",
       "KTV memory and DeepSeek Flash are retained; this is a QA-prompt control, not a full original-paper reproduction.",
       "Visual and final-fallback adapters remain explicitly documented; ordinary text-answer user prompts match the supplied Table23 template."]}
 write(out/"experiment.json",meta);write(out/"status.json",{"state":"prepared","completed":0,"total":5})
 return out
def verify(out):
 meta=read(out/"experiment.json")
 for n,h in meta["source_sha256"].items():
  if digest(project_join(ROOT, n))!=h:raise RuntimeError("Source changed: "+n)
 for n,h in meta["prompt_sha256"].items():
  if digest(out/n)!=h:raise RuntimeError("Prompt changed: "+n)
 for vid,r in meta["memories"].items():
  if memory_hashes(r["cache_dir"])!=r["sha256"]:raise RuntimeError("Memory changed: "+vid)
 return meta
def install(out):
 import cfd_pipeline,cfd_json_output
 from cfd_paper_router_test import FORMAT_ONLY
 # Re-running a notebook cell must not wrap the previously installed adapter.
 Original=getattr(cfd_pipeline.CFDPipeline,"_cfd_original_answer_base",cfd_pipeline.CFDPipeline)
 guard=added_guard()
 class OriginalAnswerPipeline(Original):
  _cfd_original_answer_base=Original
  def __init__(self,*args,**kwargs):
   super().__init__(*args,**kwargs)
   self.answer_template=cfd_pipeline.normalize_template((out/"prompt/answer_prompt_original.txt").read_text(encoding="utf-8"))
   self.localization_path=out/"prompt/localization_prompt_original.txt"
   self.localization_template=cfd_pipeline.normalize_template(self.localization_path.read_text(encoding="utf-8"))
   self.router_path=out/"prompt/router_prompt_original.txt"
   self.router_template=cfd_pipeline.normalize_template(self.router_path.read_text(encoding="utf-8"))
  def _answer_budget_prompt(self,role,options,state,fallback):
   # Counters remain in run metadata; ordinary answer prompts receive no added loop-state rules.
   state.setdefault("answer_budget_prompts",[]).append({"stage":role,"retrieval_round":state.get("iterations",0),"FINAL_FALLBACK":bool(fallback),"normal_prompt_counters_disabled":True})
   if not fallback:return ""
   return ("\nFINAL_FALLBACK=true: the program's search budget is exhausted. Return exactly Confidence, Answer, Time Period, Reason. "
       "Answer must be one supplied option letter: "+", ".join(options)+". If evidence is insufficient, retain Confidence=false and explain the gap; Time Period may be No Time.")
  def _call(self,role,prompt,state,frames=()):
   if role in {"scope_classification","scope_check"}:raise RuntimeError("Scope calls must be disabled in this experiment")
   if role.removesuffix("_validation_retry") in ANSWER_ROLES:
    if prompt.count(guard)!=1:raise RuntimeError("Expected exactly one removable extra evidence guard")
    prompt=prompt.replace(guard,"",1)
    state["trace"].append({"role":"original_answer_prompt_applied","target_role":role,
       "semantic_policy_enabled":False,"scope_guard_enabled":False,"extra_evidence_guard_enabled":False})
   return super()._call(role,prompt,state,frames)
 cfd_pipeline.CFDPipeline=OriginalAnswerPipeline
 cfd_json_output.ROUTER_CONTRACT=FORMAT_ONLY
 return OriginalAnswerPipeline
def compare(out,meta):
 from cfd_paper_router_test import details
 totals={"tested":0,"before_correct":0,"after_correct":0,"before_confident":0,"after_confident":0,
     "before_confident_correct":0,"after_confident_correct":0,"after_errors":0,
     "before_triggered_questions":0,"after_triggered_questions":0,"before_visual_answer_calls":0,"after_visual_answer_calls":0,
     "before_tokens":0,"after_tokens":0,"before_seconds":0,"after_seconds":0}
 videos=[]
 for vid in meta["video_ids"]:
  olddir=Path(meta["baseline"])/"videos"/vid;newdir=out/"videos"/vid
  previous=read(olddir/"evaluation.json")["conditions"]["ktv_paper_prompts"]
  now=read(newdir/"evaluation.json")["conditions"][CONDITION]
  before={r["question_id"]:r for r in previous["rows"]};rows=[]
  for r in now["rows"]:
   qid=r["question_id"];bd=details(olddir,"ktv_paper_prompts",qid);nd=details(newdir,CONDITION,qid)
   record=read(newdir/CONDITION/(qid+".json"))["record"]
   roles=[t.get("role") for t in record.get("trace",[])]
   if "scope_check" in roles or "scope_classification" in roles:raise RuntimeError("Unexpected scope call")
   if record.get("scope_policy"):raise RuntimeError("Scope policy unexpectedly active")
   rows.append({"question_id":qid,"before":before[qid],"after":r,"before_visual":bd,"after_visual":nd})
  entry={"videoID":vid,"tested":now["tested"],"before_correct":previous["correct"],"after_correct":now["correct"],
   "before_confident":sum(r["confidence"] is True for r in previous["rows"]),
   "after_confident":sum(r["confidence"] is True for r in now["rows"]),
   "before_confident_correct":sum(r["confidence"] is True and r["correct"] for r in previous["rows"]),
   "after_confident_correct":sum(r["confidence"] is True and r["correct"] for r in now["rows"]),
   "after_errors":now["errors"],"before_triggered_questions":sum(r["before_visual"]["frames_extracted"]>0 for r in rows),
   "after_triggered_questions":sum(r["after_visual"]["frames_extracted"]>0 for r in rows),
   "before_visual_answer_calls":sum(r["before_visual"]["visual_answer_calls"] for r in rows),
   "after_visual_answer_calls":sum(r["after_visual"]["visual_answer_calls"] for r in rows),
   "before_tokens":previous["token_usage"]["total_tokens"],"after_tokens":now["token_usage"]["total_tokens"],
   "before_seconds":previous["question_seconds"],"after_seconds":now["question_seconds"],"rows":rows}
  videos.append(entry)
  for k in totals:totals[k]+=entry[k]
 totals["before_accuracy"]=totals["before_correct"]/totals["tested"]
 totals["after_accuracy"]=totals["after_correct"]/totals["tested"]
 result={"totals":totals,"videos":videos,"changes":meta["changes"],"retained_adapters":meta["retained_adapters"],"limitations":meta["limitations"]}
 write(out/"comparison.json",result);return result
def worker(out):
 meta=verify(out);install(out)
 from cfd_memory_qa_compare import worker as qa_worker
 started=time.perf_counter()
 try:
  for i,vid in enumerate(meta["video_ids"]):
   write(out/"status.json",{"state":"running","videoID":vid,"completed":i,"total":5,"elapsed_seconds":time.perf_counter()-started})
   print(f"[{i+1}/5] "+vid,flush=True);qa_worker(out/"videos"/vid)
  result=compare(out,meta);verify(out)
  write(out/"status.json",{"state":"complete","completed":5,"elapsed_seconds":time.perf_counter()-started,"totals":result["totals"]})
  print("COMPLETE",json.dumps(result["totals"],ensure_ascii=False),flush=True)
 except Exception as exc:write(out/"status.json",{"state":"error","message":str(exc),"error_type":type(exc).__name__});raise
def launch(key):
 if not isinstance(key,str) or not key.strip():raise ValueError("Missing private API key")
 if POINTER.exists():
  old=read(POINTER);cmd=Path("/proc")/str(old["pid"])/"cmdline"
  if cmd.exists() and b"cfd_original_answer_ktv_five.py" in cmd.read_bytes():raise RuntimeError("Test already running")
 out=prepare();env=dict(os.environ);env["DEEPSEEK_API_KEY"]=key
 with (out/"worker.log").open("w",encoding="utf-8") as log:
  proc=subprocess.Popen([str(runtime_python()),"-u",str(Path(__file__)),"worker",str(out)],cwd=ROOT,env=env,
   stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 job={"pid":proc.pid,"output_dir":str(out),"key_saved_to_disk":False};write(POINTER,job);print("Original answer prompt test:",json.dumps(job));return job
if __name__=="__main__":
 if len(sys.argv)==3 and sys.argv[1]=="worker":worker(Path(sys.argv[2]))
 else:raise SystemExit("Notebook: cfd_original_answer_ktv_five.launch(_deepseek_key)")
