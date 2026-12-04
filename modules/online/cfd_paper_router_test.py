"""Original paper router control on existing KTV and uniform card memories."""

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

import hashlib,json,os,subprocess,sys,time
from pathlib import Path
ROOT=Path(str(project_root()))
BASE=project_join(ROOT, "outputs/videomme")
POINTER=BASE/"latest_paper_router_test.json"
FORMAT_ONLY="""CFD_TASK_ROLE: VISUAL_NEED_ROUTER
Execute the routing task and decision rubric supplied in the user message.
This system message only specifies representation; it adds no routing decision criteria.
Return exactly one valid JSON object with exactly four fields:
Confidence: a JSON boolean.
Answer: the uppercase string YES or NO.
Time Period: the string No Time.
Reason: a string.
Do not add Markdown, surrounding text, or a top-level type field.
"""
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix(p.suffix+".tmp")
 t.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding="utf-8");t.replace(p)
def clean_copy(raw):
 # PDF line-wrap/spacing repair only. Preserve the user's original file.
 return raw.replace("tem\nporal","temporal").replace("C)Keywordheuristics","C) Keyword heuristics")
def prepare():
 route=project_join(ROOT, "prompt/route_prompt.txt")
 if not route.is_file():raise FileNotFoundError(route)
 raw=route.read_text(encoding="utf-8");router=clean_copy(raw)
 from cfd_pipeline import normalize_template,fill_template
 router=normalize_template(router)
 fill_template(router,{"{start}":0,"{end}":1,"{Event Memory}":"memory","{Reason}":"gap","{Question and Options}":"question"})
 uniform=Path(read(BASE/"latest_uniform_card_test.json")["output_dir"])
 if not (uniform/"comparison.json").exists():raise RuntimeError("Uniform baseline incomplete")
 semantic=Path(read(BASE/"latest_semantic_option_retest.json")["output_dir"])
 baseline_ktv=semantic/"videos/Cb91B0wZYLE"
 cfg=read(uniform/"qa/config.json")
 ktv_index=read(baseline_ktv/"config.json")["indexes"]["ktv_scope_guard"]
 uniform_index=read(uniform/"qa/config.json")["indexes"]["ktv_scope_guard"]
 cfg["indexes"]={"ktv_paper_router":ktv_index,"uniform_paper_router":uniform_index}
 cfg["scope_guard_conditions"]=list(cfg["indexes"])
 cfg["condition_order"]="Interleaved by question; swap condition order on alternate questions"
 cfg["test_purpose"]="Original paper Table24 localization + user Table25 router with format-only router system. Latest semantic-option QA and scope guard retained."
 out=BASE/("paper_router_card_"+str(time.time_ns()));out.mkdir()
 (out/"prompt").mkdir()
 (out/"prompt/route_prompt_user_raw.txt").write_text(raw,encoding="utf-8")
 (out/"prompt/router_prompt_original.txt").write_text(router,encoding="utf-8")
 localizer=normalize_template((project_join(ROOT, "prompt/localization_prompt_original.txt")).read_text(encoding="utf-8"))
 fill_template(localizer,{"{video length}":1,"{Current Memory List (Time Period + Content Description)}":"memory","{Question and Options}":"question","{Already Searched Time Periods}":"[]"})
 (out/"prompt/localization_prompt_original.txt").write_text(localizer,encoding="utf-8")
 write(out/"config.json",cfg);write(out/"questions.json",read(uniform/"qa/questions.json"))
 metadata={"router_input":str(route),"router_raw_sha256":hashlib.sha256(raw.encode()).hexdigest(),
   "router_normalized_sha256":hashlib.sha256(router.encode()).hexdigest(),
   "router_system_format_only":FORMAT_ONLY,"baselines":{"ktv_paper_router":str(baseline_ktv/"evaluation.json"),
   "uniform_paper_router":str(uniform/"qa/evaluation.json")},
   "baseline_condition":"ktv_scope_guard","semantic_option_policy":True,
   "localization_input":str(project_join(ROOT, "prompt/localization_prompt_original.txt")),"localization_sha256":hashlib.sha256(localizer.encode()).hexdigest(),
   "changed":["paper Table24 localization user prompt","paper Table25 routing user prompt","format-only router system"],
   "unchanged":["memory records","question/options","model","scope guard","answer policy","frame budgets"],
   "source_hashes":{n:hashlib.sha256((project_join(ROOT, n)).read_bytes()).hexdigest() for n in ["cfd_pipeline.py","cfd_json_output.py","cfd_evidence_scope.py","cfd_semantic_option_retest.py","cfd_memory_qa_compare.py",Path(__file__).name]},
   "limitations":["One video, three questions, two memory conditions. Historical baseline; stochastic API and retrieval trajectories may vary.",
   "This restores paper Table24 and Table25 user prompts, not the entire original CFD pipeline. Additional QA guards and the semantic option policy remain active.",
   "User route file preserved; only PDF split word and spacing are repaired in experiment snapshot."]}
 write(out/"router_profile.json",metadata)
 return out
def install_profile(out):
 import cfd_json_output,cfd_evidence_scope
 from cfd_semantic_option_retest import rewrite
 Original=cfd_evidence_scope.ScopeGuardPipeline
 router_path=out/"prompt/router_prompt_original.txt"
 from cfd_pipeline import normalize_template
 class PaperRouterPipeline(Original):
  def __init__(self,*args,**kwargs):
   super().__init__(*args,**kwargs)
   self.router_path=router_path
   self.router_template=normalize_template(router_path.read_text(encoding="utf-8"))
   self.localization_path=out/"prompt/localization_prompt_original.txt"
   self.localization_template=normalize_template(self.localization_path.read_text(encoding="utf-8"))
  def _call(self,role,prompt,state,frames=()):
   updated=rewrite(role,prompt)
   if updated!=prompt:state["trace"].append({"role":"semantic_option_policy_applied","target_role":role})
   return super()._call(role,updated,state,frames)
 cfd_json_output.ROUTER_CONTRACT=FORMAT_ONLY
 cfd_evidence_scope.ScopeGuardPipeline=PaperRouterPipeline
 return PaperRouterPipeline
def details(out,condition,qid):
 r=read(out/condition/(qid+".json"))["record"];calls=[t for t in r.get("trace",[]) if t.get("role")=="router"]
 votes=[]
 for t in calls:
  try:votes.append(json.loads(t["raw_output"]).get("Answer"))
  except (ValueError,KeyError):pass
 return {"frames_extracted":r.get("frames_extracted",0),"frames_submitted":r.get("frames_submitted",0),
   "router_yes":votes.count("YES"),"router_no":votes.count("NO"),
   "visual_answer_calls":sum(t.get("role")=="visual_answer" for t in r.get("trace",[])),
   "prompt_sources":r.get("prompt_sources"),"prompt_sha256":r.get("prompt_sha256")}
def worker(out):
 meta=read(out/"router_profile.json")
 for name,h in meta["source_hashes"].items():
  if hashlib.sha256((project_join(ROOT, name)).read_bytes()).hexdigest()!=h:raise RuntimeError("Code changed: "+name)
 install_profile(out)
 from cfd_memory_qa_compare import worker as qa_worker
 qa_worker(out)
 evaluation=read(out/"evaluation.json");comparison={}
 for cond,new in evaluation["conditions"].items():
  old=read(meta["baselines"][cond])["conditions"][meta["baseline_condition"]]
  before={r["question_id"]:r for r in old["rows"]};rows=[]
  for r in new["rows"]:
   d=details(out,cond,r["question_id"])
   rows.append({"question_id":r["question_id"],"before_answer":before[r["question_id"]]["prediction"],
       "before_correct":before[r["question_id"]]["correct"],"before_confidence":before[r["question_id"]]["confidence"],
       "after":r,**d})
  comparison[cond]={"before_correct":old["correct"],"after_correct":new["correct"],"tested":new["tested"],
     "before_tokens":old["token_usage"]["total_tokens"],"after_tokens":new["token_usage"]["total_tokens"],
     "after_seconds":new["question_seconds"],"after_triggered_questions":sum(r["frames_extracted"]>0 for r in rows),
     "after_visual_answer_calls":sum(r["visual_answer_calls"] for r in rows),"rows":rows}
 write(out/"comparison.json",{"conditions":comparison,"limitations":meta["limitations"]})
 print("PAPER_ROUTER_COMPARISON",json.dumps(comparison,ensure_ascii=False),flush=True)
def launch(key):
 if not isinstance(key,str) or not key.strip():raise ValueError("Missing private API key")
 if POINTER.exists():
  prev=read(POINTER);cmd=Path("/proc")/str(prev["pid"])/"cmdline"
  if cmd.exists() and b"cfd_paper_router_test.py" in cmd.read_bytes():raise RuntimeError("Test already running")
 out=prepare();env=dict(os.environ);env["DEEPSEEK_API_KEY"]=key
 with (out/"worker.log").open("w",encoding="utf-8") as log:
  proc=subprocess.Popen([str(runtime_python()),"-u",str(Path(__file__)),"worker",str(out)],
    cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 job={"pid":proc.pid,"output_dir":str(out),"key_saved_to_disk":False};write(POINTER,job);print("Original router test:",json.dumps(job));return job
if __name__=="__main__":
 if len(sys.argv)==3 and sys.argv[1]=="worker":worker(Path(sys.argv[2]))
 else:raise SystemExit("Notebook: cfd_paper_router_test.launch(_deepseek_key)")
