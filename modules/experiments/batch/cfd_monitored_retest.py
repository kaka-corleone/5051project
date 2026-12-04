"""Fresh full 20-question retest with JSON, time conversion, step timing and GPU sampling."""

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

import os,json,time,hashlib
from pathlib import Path
from dataclasses import asdict
from openai import OpenAI
import cfd_time_normalization
from cfd_pipeline import CFDPipeline,Config,extract_frames
from cfd_long_video_test import RoutedClient,score,ROOT,VIDEO,CACHE,QUESTIONS,ANSWERS
from cfd_json_output import JSONConstrainedClient
from cfd_caption_clips import write_json
from cfd_run_monitor import RunMonitor
from cfd_token_accounting import token_report
class ObservedPipeline(CFDPipeline):
 def __init__(self,monitor,*args,**kwargs):self.monitor=monitor;super().__init__(*args,**kwargs)
 def _answer(self,role,*args,**kwargs):
  with self.monitor.span(role):return super()._answer(role,*args,**kwargs)
 def _localize(self,*args,**kwargs):
  with self.monitor.span('localization'):return super()._localize(*args,**kwargs)
 def _route(self,*args,**kwargs):
  with self.monitor.span('router'):return super()._route(*args,**kwargs)

def run(client,output,online_visual=False,require_clip_read=False):
 output=Path(output);output.mkdir(parents=True,exist_ok=True)
 if (output/'run_config.json').exists():raise RuntimeError('Use a fresh output directory for a full rerun')
 monitor=RunMonitor(output,interval=1.0).start();predictions={};evaluation=None;completed=False
 original_normalizer=cfd_time_normalization.normalize_question_times
 def normalized(question):
  with monitor.span('question_preprocessing'):return original_normalizer(question)
 def frames(*args,**kwargs):
  with monitor.span('frame_extraction'):return extract_frames(*args,**kwargs)
 cfd_time_normalization.normalize_question_times=normalized
 try:
  with monitor.span('initialization_and_index_loading'):
   wrapped=JSONConstrainedClient(client,retries=1)
   wrapped.context_provider=lambda:{"question_id":monitor.question_id,"stage":monitor.stack[-1] if monitor.stack else "between_stages"}
   config=Config(max_frame_side=896,disable_thinking=True,normalize_question_times=True,require_clip_read=require_clip_read)
   pipeline=ObservedPipeline(monitor,wrapped,'deepseek-flash',VIDEO,CACHE,project_join(ROOT, 'prompt'),output/'queries',config=config,frame_extractor=frames)
   questions=[{k:q[k] for k in ['id','question','options']} for q in json.loads(QUESTIONS.read_text())]
   assert len(questions)==20 and len({q['id'] for q in questions})==20
   files=['cfd_pipeline.py','cfd_json_output.py','cfd_time_normalization.py','cfd_monitored_retest.py','cfd_run_monitor.py','cfd_token_accounting.py']
   write_json(output/'run_config.json',{'model':'deepseek-flash','visual_model':'deepseek-flash' if online_visual else 'qwen3-vl-8b','pipeline_order':'memory_first','direct_online_visual':online_visual,'memory_policy':'force_related_clip_read' if require_clip_read else 'story_first_early_exit','config':asdict(config),'question_count':20,'offline_index_reused':True,'local_model_already_running':True,'force_event_time_filter':False,'source_sha256':{f:hashlib.sha256((project_join(ROOT, f)).read_bytes()).hexdigest() for f in files},'question_sha256':hashlib.sha256(QUESTIONS.read_bytes()).hexdigest(),'memory_sha256':hashlib.sha256(json.dumps(pipeline.events+pipeline.clips,sort_keys=True).encode()).hexdigest()})
  for i,q in enumerate(questions,1):
   monitor.question_id=q['id'];print('QUESTION',i,'/20',q['id'],flush=True);before=len(wrapped.format_attempts)
   with monitor.span('question_total'):
    try:record=pipeline.run(q['question'],q['options'])
    except Exception:record=pipeline.last_record
    predictions[q['id']]=record
    write_json(output/(q['id']+'.json'),{'record':record,'format_attempts':wrapped.format_attempts[before:]})
    write_json(output/'token_usage_summary.json',token_report(wrapped.format_attempts))
   write_json(output/'progress.json',{'state':'running','completed':i,'total':20,'elapsed_seconds':time.perf_counter()-monitor.origin})
  monitor.question_id=None
  with monitor.span('scoring_and_evidence_checks'):
   evaluation=score(predictions,json.loads(ANSWERS.read_text()))
   references=json.loads(ANSWERS.read_text());warnings=[]
   for qid,record in predictions.items():
    answer=record.get('answer') or {};periods=answer.get('Time Period')
    if not record['error'] and isinstance(periods,list):
     missing=[t for t in references[qid]['evidence_timestamps_seconds'] if not any(a-15<=t<=b+15 for a,b in periods)]
     if missing:warnings.append({'id':qid,'uncovered_reference_timestamps':missing,'reported_periods':periods})
   evaluation['evidence_time_warnings']=warnings;evaluation['evidence_check_scope']='Anchor coverage heuristic with 15-second tolerance, not semantic grounding validation.'
   evaluation['json_api_attempts']=len(wrapped.format_attempts);evaluation['invalid_json_attempts']=sum(not x['valid_json_object'] for x in wrapped.format_attempts)
   tokens=token_report(wrapped.format_attempts)
   evaluation['token_usage']=tokens['overall']
   evaluation['online_visual_model']='deepseek-flash' if online_visual else 'qwen3-vl-8b'
   evaluation['clip_memory_coverage']={qid:{'read':bool(record.get('clip_memory_reads')),'events':record.get('clip_memory_reads',[]),'error':record['error']} for qid,record in predictions.items()}
   if require_clip_read and any(not record.get('clip_memory_reads') and not record['error'] for record in predictions.values()):
    raise RuntimeError('Mandatory clip-memory pass was skipped without a recorded error')
   write_json(output/'token_usage_summary.json',tokens)
   write_json(output/'json_format_attempts.json',wrapped.format_attempts);write_json(output/'evaluation.json',evaluation)
  completed=True
  print('EVALUATION',json.dumps(evaluation['summary'],ensure_ascii=False),flush=True)
  return evaluation
 finally:
  cfd_time_normalization.normalize_question_times=original_normalizer
  write_json(output/'token_usage_summary.json',token_report(wrapped.format_attempts) if "wrapped" in locals() else token_report([]))
  performance=monitor.close()
  state='complete' if completed else 'error'
  write_json(output/'progress.json',{'state':state,'completed':len(predictions),'total':20,'elapsed_seconds':performance['elapsed_seconds']})
  print('PERFORMANCE',json.dumps(performance['overall_gpu']),flush=True)

if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args()
 key=os.environ.get('DEEPSEEK_API_KEY')
 if not key:raise SystemExit('Launch from the hidden-key notebook cell')
 text=OpenAI(base_url='https://api.deepseek.com',api_key=key,timeout=600,default_headers={'Accept-Encoding':'identity'})
 local=OpenAI(base_url='http://127.0.0.1:8000/v1',api_key='EMPTY',timeout=600,default_headers={'Accept-Encoding':'identity'})
 run(RoutedClient(text,'deepseek-flash',local),a.output)
