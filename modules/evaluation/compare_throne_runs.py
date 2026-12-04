"""Compare saved predictions; never issues a model request or alters baseline scores."""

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

from pathlib import Path
import json,collections
from cfd_pipeline import parse_dictionary,validate_answer
from cfd_caption_clips import write_json
ROOT=Path(str(project_root()));BASE=project_join(ROOT, 'outputs/throne_30min_test')

def analyze(name,references,questions):
 d=BASE/name
 if json.loads((d/'progress.json').read_text())['state']!='complete':raise RuntimeError('Wait for the full suite to finish')
 evaluation=json.loads((d/'evaluation.json').read_text());stats=collections.defaultdict(lambda:{'calls':0,'seconds':0.0});models=collections.Counter();temporal_warnings=[];recovered=[]
 image_calls=[];terminations=collections.Counter();errors=collections.Counter()
 for row in evaluation['rows']:
  qid=row['id'];record=json.loads((d/(qid+'.json')).read_text())['record'];terminations[record['termination'] or 'error']+=1
  if record['error']:errors[record['error']['type']+': '+record['error']['message']]+=1
  for t in record['trace']:
   if 'raw_output' not in t:continue
   stats[t['role']]['calls']+=1;stats[t['role']]['seconds']+=t['seconds'];models[t.get('actual_model','unrecorded')]+=1
   if t['frame_timestamps']:
    image_calls.append({'id':qid,'role':t['role'],'model':t.get('actual_model'),'frame_count':len(t['frame_timestamps'])})
  answer=record.get('answer') or {};periods=answer.get('Time Period')
  if not record['error'] and isinstance(periods,list):
   timestamps=references[qid]['evidence_timestamps_seconds']
   covered=[t for t in timestamps if any(a-15<=t<=b+15 for a,b in periods)]
   if len(covered)<len(timestamps):temporal_warnings.append({'id':qid,'reported_periods':periods,'reference_timestamps':timestamps,'uncovered_timestamps':[t for t in timestamps if t not in covered]})
  # Recover only a recognized outer formatting delimiter. Predictions and scoring stay unchanged.
  if record['error'] and record['error']['type']=='SyntaxError' and record['trace']:
   raw=record['trace'][-1].get('raw_output','').strip()
   if raw.startswith('{%') and raw.endswith('%}'):
    try:
     result=validate_answer(parse_dictionary('{'+raw[2:-2]+'}'),questions[qid]['options'],1800.131666)
     recovered.append({'id':qid,'normalization':'outer {% %} replaced by { } only','parsed_answer':result,'letter_matches_reference':result['Answer']==references[qid]['answer'],'included_in_baseline':False})
    except (ValueError,SyntaxError,TypeError):pass
 api_seconds=sum(v['seconds'] for v in stats.values())
 return {'summary':evaluation['summary'],'error_breakdown':dict(errors),'termination_counts':dict(terminations),'online_stage_timings':dict(stats),'actual_model_call_counts':dict(models),'image_calls':image_calls,'non_api_seconds':max(0,evaluation['summary']['query_seconds']-api_seconds),'temporal_evidence_warnings':temporal_warnings,'temporal_check_note':'Heuristic only: reference anchor timestamps outside reported periods with 15s tolerance; not a semantic evidence-accuracy metric.','formatting_only_recovery':recovered,'saved_evaluation':str(d/'evaluation.json')}

if __name__=='__main__':
 refs=json.loads((project_join(ROOT, 'test_questions/throne_30min_answers.json')).read_text());qs={q['id']:q for q in json.loads((project_join(ROOT, 'test_questions/throne_30min_questions.json')).read_text())}
 local=analyze('local_8b_v1',refs,qs);cloud=analyze('deepseek_text_local_vision_v1',refs,qs)
 assert all(x['model']=='qwen3-vl-8b' for x in cloud['image_calls']), 'Unexpected image destination'
 report={'state':'complete','benchmark_type':'20 self-authored diagnostic questions; not the paper benchmark','local_8b':local,'deepseek_text_local_vision':cloud,'comparison_scope':'Identical saved questions, memory files and CFD budgets. Text reasoning service differs. Historical baseline errors remain scored as failures.','frames_sent_to_external_api':0}
 write_json(BASE/'model_comparison.json',report)
 print(json.dumps(report,ensure_ascii=False,indent=2))
