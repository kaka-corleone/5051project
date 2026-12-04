"""Retest the same five memories with semantic option matching; no offline regeneration."""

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
POINTER=BASE/"latest_semantic_option_retest.json"
ANSWER_ROLES={"story_answer","clip_answer","visual_answer","fallback"}
SEMANTIC_POLICY="""
Semantic option matching policy:
Judge which supplied option's core meaning answers the question using the supplied video evidence.
Paraphrases and equivalent meanings are acceptable; evidence need not reproduce the wording of an option verbatim.
Distinguish the option's factual, discriminating content from purely promotional or rhetorical embellishment.
Do not reject an otherwise uniquely supported core answer solely because non-discriminating promotional wording or stylistic phrasing is not literally stated in the memories.
Do not require evidence for a rhetorical claim when it is irrelevant to distinguishing the candidate answers.
Never discard a factual distinction needed for the question: who, what action, object identity, causal explanation, sequence, time, quantity, negation, or an all-of-the-above condition.
Use only observations or statements in the supplied memories and attached frames. An option is a candidate answer, never an evidence source.
A missing detail is unknown, not evidence of absence. Do not invent facts, motives, dialogue, numerical results or causal links.
Confidence=true requires evidence that uniquely supports the core answer at the requested scope; otherwise continue retrieval using Confidence=false and No Answer during normal attempts.
At FINAL_FALLBACK=true choose one legal option even if uncertainty remains, retaining Confidence=false when evidence is insufficient.
For Time Period cite supporting video intervals. For Reason explain how the observed evidence supports the core answer, without claiming unverified embellishments as facts.
When auditing evidence quotes, quote actual memory passages exactly; never quote the option itself as if it appeared in the memory.
"""
def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))
def write(path,value):
 p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
 t=p.with_name(p.name+".tmp");t.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf-8");t.replace(p)
def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def original_guard():
 tree=ast.parse((project_join(ROOT, "cfd_pipeline.py")).read_text(encoding="utf-8"))
 values=[n.value for n in ast.walk(tree) if isinstance(n,ast.Constant) and isinstance(n.value,str) and n.value.startswith("\nEvidence sufficiency guard (reproduction extension): ")]
 if len(values)!=1:raise RuntimeError("Cannot uniquely identify the existing evidence guard")
 return values[0]
OLD_GUARD=original_guard()
def rewrite(role,prompt):
 base=role.removesuffix("_validation_retry")
 if base in ANSWER_ROLES:
  if prompt.count(OLD_GUARD)!=1:raise RuntimeError("Answer guard changed; do not silently append conflicting rules")
  return prompt.replace(OLD_GUARD,SEMANTIC_POLICY,1)
 if role=="scope_check":return prompt+"\n"+SEMANTIC_POLICY
 return prompt
def fingerprint(cache):
 c=Path(cache)
 return {str(f.relative_to(c)):digest(f) for pattern in ["clips_original_prompt/clip_*.json","events_original_prompt/event_*.json"] for f in sorted(c.glob(pattern))}
def check_snapshot(out):
 cfg=read(out/"experiment.json")
 for name,h in cfg["source_hashes"].items():
  if digest(project_join(ROOT, name))!=h:raise RuntimeError("Source changed: "+name)
 for vid,info in cfg["memories"].items():
  if fingerprint(info["cache_dir"])!=info["sha256"]:raise RuntimeError("Memory changed: "+vid)
 return cfg
def prepare():
 batch=Path(read(BASE/"latest_batch_ktv_job.json")["output_dir"])
 if read(batch/"status.json")["state"]!="complete":raise RuntimeError("Baseline batch must be complete")
 manifest=read(batch/"manifest.json")
 out=BASE/("semantic_option_retest_"+str(time.time_ns()));out.mkdir()
 memories={}
 for vid in manifest["video_ids"]:
  source=batch/"videos"/vid
  runs=sorted(source.glob("offline_*"))
  d=next(d for d in reversed(runs) if read(d/"status.json")["state"]=="complete")
  index=read(d/"offline_index.json")
  cache=index["cache_dir"]
  qa_source=sorted(source.glob("qa_*"))[0]
  qa_cfg=read(qa_source/"config.json")
  questions=read(source/"questions.json")
  if any("answer" in q for q in questions) or len(questions)!=3:raise ValueError("Invalid model question input")
  dest=out/"videos"/vid;dest.mkdir(parents=True)
  write(dest/"config.json",qa_cfg);write(dest/"questions.json",questions)
  memories[vid]={"cache_dir":cache,"sha256":fingerprint(cache)}
 cfg={"baseline_batch":str(batch),"video_ids":manifest["video_ids"],"memories":memories,
      "semantic_policy":SEMANTIC_POLICY,"replaced_guard":OLD_GUARD,
      "source_hashes":{name:digest(project_join(ROOT, name)) for name in ["cfd_pipeline.py","cfd_evidence_scope.py","cfd_json_output.py","cfd_memory_qa_compare.py","cfd_token_accounting.py",Path(__file__).name]},
      "change":"Replace the extra answer sufficiency guard with semantic option matching; apply the same interpretation to evidence-scope audit. Exact memory quote validation remains enabled.",
      "unchanged":["offline memories","question and options","DeepSeek Flash","max_iterations=5","memory-first retrieval","router","scope classifier","fine-read scope requirement","JSON contracts"],
      "comparison_limit":"Historical baseline versus one new run; cloud generation and retrieval can vary. This is not a simultaneous controlled A/B estimate.",
      "api_key_saved_to_disk":False}
 write(out/"experiment.json",cfg)
 write(out/"status.json",{"state":"prepared","completed":0,"total":len(cfg["video_ids"])})
 return out
def worker(out):
 cfg=check_snapshot(out)
 sys.path.insert(0,str(ROOT))
 import cfd_evidence_scope
 Original=cfd_evidence_scope.ScopeGuardPipeline
 class SemanticScopePipeline(Original):
  def _call(self,role,prompt,state,frames=()):
   updated=rewrite(role,prompt)
   if updated!=prompt:
    state["trace"].append({"role":"semantic_option_policy_applied","target_role":role,
      "old_prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest(),
      "new_prompt_sha256":hashlib.sha256(updated.encode()).hexdigest()})
   return super()._call(role,updated,state,frames)
 cfd_evidence_scope.ScopeGuardPipeline=SemanticScopePipeline
 from cfd_memory_qa_compare import worker as qa_worker
 started=time.perf_counter()
 try:
  for i,vid in enumerate(cfg["video_ids"]):
   write(out/"status.json",{"state":"running","videoID":vid,"completed":i,"total":len(cfg["video_ids"]),"elapsed_seconds":time.perf_counter()-started})
   print(f"[{i+1}/{len(cfg['video_ids'])}] "+vid,flush=True)
   qa_worker(out/"videos"/vid)
  # Baseline answers and reference scores are used for comparison only after every new prediction has been saved.
  comparisons=[];totals={"tested":0,"before_correct":0,"after_correct":0,"before_confident":0,
     "after_confident":0,"before_confident_correct":0,"after_confident_correct":0,"after_errors":0,
     "before_tokens":0,"after_tokens":0,"before_seconds":0,"after_seconds":0}
  for vid in cfg["video_ids"]:
   previous=read(Path(cfg["baseline_batch"])/"videos"/vid/"report.json")
   now=read(out/"videos"/vid/"evaluation.json")["conditions"]["ktv_scope_guard"]
   before={r["question_id"]:r for r in previous["question_rows"]}
   rows=[]
   for row in now["rows"]:
    old=before[row["question_id"]]
    rows.append({"question_id":row["question_id"],"before_answer":old["prediction"],"after_answer":row["prediction"],
      "reference":row["reference"],"before_correct":old["correct"],"after_correct":row["correct"],
      "before_confidence":old["confidence"],"after_confidence":row["confidence"],
      "before_termination":old["termination"],"after_termination":row["termination"],
      "after_reason":row["reason"],"after_error":row["error"]})
   entry={"videoID":vid,"tested":now["tested"],"before_correct":previous["correct"],"after_correct":now["correct"],
      "before_confident":sum(r["confidence"] is True for r in previous["question_rows"]),
      "after_confident":sum(r["confidence"] is True for r in now["rows"]),
      "before_confident_correct":previous["confident_correct"],
      "after_confident_correct":sum(r["confidence"] is True and r["correct"] for r in now["rows"]),
      "before_tokens":previous["online_tokens"]["total_tokens"],"after_tokens":now["token_usage"]["total_tokens"],
      "before_seconds":previous["qa_seconds"],"after_seconds":now["question_seconds"],
      "after_errors":now["errors"],"rows":rows}
   comparisons.append(entry)
   for k in totals:totals[k]+=entry[k]
   print("RESULT",json.dumps(entry,ensure_ascii=False),flush=True)
  totals["before_accuracy"]=totals["before_correct"]/totals["tested"]
  totals["after_accuracy"]=totals["after_correct"]/totals["tested"]
  totals["before_confident_coverage"]=totals["before_confident"]/totals["tested"]
  totals["after_confident_coverage"]=totals["after_confident"]/totals["tested"]
  result={"totals":totals,"videos":comparisons,"limitation":cfg["comparison_limit"]}
  write(out/"comparison.json",result)
  check_snapshot(out)
  write(out/"status.json",{"state":"complete","completed":len(cfg["video_ids"]),"elapsed_seconds":time.perf_counter()-started,"totals":totals})
  print("COMPLETE",json.dumps(totals,ensure_ascii=False),flush=True)
 except Exception as exc:
  write(out/"status.json",{"state":"error","message":str(exc),"error_type":type(exc).__name__})
  raise
def launch(key):
 if not isinstance(key,str) or not key.strip():raise ValueError("Missing private API key")
 if POINTER.exists():
  old=read(POINTER);cmd=Path("/proc")/str(old["pid"])/"cmdline"
  if cmd.exists() and b"cfd_semantic_option_retest.py" in cmd.read_bytes():raise RuntimeError("Retest already running")
 out=prepare();env=dict(os.environ);env["DEEPSEEK_API_KEY"]=key
 with (out/"worker.log").open("a",encoding="utf-8") as log:
  proc=subprocess.Popen([str(runtime_python()),"-u",str(Path(__file__).resolve()),"worker",str(out)],
   cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 job={"pid":proc.pid,"output_dir":str(out),"key_saved_to_disk":False}
 write(POINTER,job);print("Semantic retest started:",json.dumps(job));return job
if __name__=="__main__":
 if len(sys.argv)==3 and sys.argv[1]=="worker":worker(Path(sys.argv[2]))
 else:raise SystemExit("Launch from notebook: cfd_semantic_option_retest.launch(_deepseek_key)")
