"""Single Video-MME pilot. Offline uses local 8B; online uses private in-memory API key."""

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

import argparse,json,os,subprocess,time,hashlib
from pathlib import Path
from dataclasses import asdict
from types import SimpleNamespace
from cfd_caption_clips import write_json
from cfd_run_monitor import RunMonitor
ROOT=Path(str(project_root()))
DATA=project_join(ROOT, 'benchmarks/Video-MME')
POINTER=project_join(ROOT, 'outputs/videomme/latest_single_job.json')
def status(out,stage,state,**kwargs):write_json(out/(stage+'_status.json'),dict(stage=stage,state=state,updated_at_unix=time.time(),**kwargs))
def offline(out):
 import cfd_offline_pipeline as op
 cfg=json.loads((out/'selection.json').read_text());video=Path(cfg['video_path'])
 monitor=RunMonitor(out/'offline_monitor',interval=1).start()
 originals={name:getattr(op,name) for name in ['ensure_service','generate_clips','generate_events']}
 original_subprocess=op.subprocess
 def timed(name,function):
  def call(*args,**kwargs):
   status(out,'offline','running',current_stage=name)
   with monitor.span(name):return function(*args,**kwargs)
  return call
 op.ensure_service=timed('local_model_service_startup',originals['ensure_service'])
 op.generate_clips=timed('clip_memory_generation',originals['generate_clips'])
 op.generate_events=timed('event_memory_generation',originals['generate_events'])
 op.subprocess=SimpleNamespace(**{**vars(subprocess), 'run':timed('segmentation',subprocess.run)})
 try:
  status(out,'offline','running',current_stage='initialization')
  result=op.run(video,Path(cfg.get('offline_project_root',str(ROOT))),max_event_seconds=cfg['max_event_seconds'])
  write_json(out/'offline_index.json',result)
  status(out,'offline','complete',index_manifest=result['cache_dir']+'/index_manifest.json')
 except Exception as exc:
  status(out,'offline','error',error_type=type(exc).__name__,message=str(exc));raise
 finally:
  for name,value in originals.items():setattr(op,name,value)
  op.subprocess=original_subprocess
  report=monitor.close();print('OFFLINE_PERFORMANCE',json.dumps(report['overall_gpu']),flush=True)
def qa(out):
 from openai import OpenAI
 from cfd_pipeline import CFDPipeline,Config,extract_frames
 from cfd_json_output import JSONConstrainedClient
 from cfd_token_accounting import token_report
 key=os.environ.get('DEEPSEEK_API_KEY')
 if not key:raise RuntimeError('Start QA using launch_qa(key) in your private notebook')
 status(out,'qa','waiting_for_offline')
 deadline=time.monotonic()+14400
 while True:
  f=out/'offline_status.json';state=json.loads(f.read_text()) if f.exists() else {}
  if state.get('state')=='error':status(out,'qa','waiting_for_offline_recovery')
  if state.get('state')=='complete' and (out/'offline_monitor/performance_summary.json').exists():break
  if time.monotonic()>deadline:raise TimeoutError('Offline indexing wait timed out')
  time.sleep(3)
 monitor=RunMonitor(out/'qa_monitor',interval=1).start();attempts=[];predictions={}
 class Observed(CFDPipeline):
  def _answer(self,role,*args,**kwargs):
   with monitor.span(role):return super()._answer(role,*args,**kwargs)
  def _localize(self,*args,**kwargs):
   with monitor.span('localization'):return super()._localize(*args,**kwargs)
  def _route(self,*args,**kwargs):
   with monitor.span('router'):return super()._route(*args,**kwargs)
 def frames(*args,**kwargs):
  with monitor.span('frame_extraction'):return extract_frames(*args,**kwargs)
 try:
  status(out,'qa','running')
  cfg=json.loads((out/'selection.json').read_text());index=json.loads((out/'offline_index.json').read_text())
  with monitor.span('online_initialization'):
   client=JSONConstrainedClient(OpenAI(base_url='https://api.deepseek.com',api_key=key,timeout=600,default_headers={'Accept-Encoding':'identity'}),retries=1)
   client.context_provider=lambda:{'question_id':monitor.question_id,'stage':monitor.stack[-1] if monitor.stack else 'between_stages'}
   config=Config(max_frame_side=896,disable_thinking=True,normalize_question_times=True,require_clip_read=False)
   pipeline=Observed(client,'deepseek-flash',cfg['video_path'],index['cache_dir'],project_join(ROOT, 'prompt'),out/'queries',config=config,frame_extractor=frames)
   questions=json.loads((out/'questions.json').read_text())
   write_json(out/'qa_config.json',{'model':'deepseek-flash','visual_model':'deepseek-flash','config':asdict(config),'memory_first':True,'external_subtitles':False,'audio_input':False,'question_count':len(questions),'source_hashes':{n:hashlib.sha256((project_join(ROOT, n)).read_bytes()).hexdigest() for n in ['cfd_pipeline.py','cfd_json_output.py','cfd_videomme_single.py']}})
  for q in questions:
   qid=q['question_id'];monitor.question_id=qid;before=len(client.format_attempts)
   print('QUESTION',qid,q['question'],flush=True)
   options={x.split('.',1)[0].strip():x.split('.',1)[1].strip() for x in q['options']}
   if set(options)!={'A','B','C','D'}:raise ValueError('Unexpected benchmark options')
   with monitor.span('question_total'):
    try:record=pipeline.run(q['question'],options)
    except Exception:record=pipeline.last_record
    if not record:raise RuntimeError('Question failed before producing a record')
   predictions[qid]=record
   write_json(out/(qid+'.json'),{'record':record,'format_attempts':client.format_attempts[before:]})
   write_json(out/'token_usage_summary.json',token_report(client.format_attempts))
   status(out,'qa','running',completed=len(predictions),total=len(questions))
  monitor.question_id=None
  with monitor.span('scoring'):
   # Reference answers are first loaded only after all model predictions have been saved.
   refs={x['question_id']:x['answer'] for x in json.loads((DATA/'long10_answers.json').read_text())}
   rows=[]
   for qid,record in predictions.items():
    answer=record.get('answer') or {};actual=answer.get('Answer','No Answer')
    rows.append({'question_id':qid,'prediction':actual,'reference':refs[qid],'correct':not record.get('error') and actual==refs[qid],'confidence':answer.get('Confidence'),'reason':answer.get('Reason'),'time_period':answer.get('Time Period'),'error':record.get('error'),'termination':record.get('termination'),'seconds':record.get('elapsed_seconds'),'frames_extracted':record.get('frames_extracted',0)})
   tokens=token_report(client.format_attempts);evaluation={'tested':len(rows),'correct':sum(x['correct'] for x in rows),'accuracy':sum(x['correct'] for x in rows)/len(rows),'errors':sum(x['error'] is not None for x in rows),'rows':rows,'token_usage':tokens['overall'],'format_repaired_responses':sum(x.get('format_repaired',False) for x in client.format_attempts)}
   write_json(out/'evaluation.json',evaluation);write_json(out/'json_format_attempts.json',client.format_attempts)
  status(out,'qa','complete',tested=evaluation['tested'],correct=evaluation['correct'])
  print('EVALUATION',json.dumps(evaluation,ensure_ascii=False),flush=True)
 except Exception as exc:
  status(out,'qa','error',error_type=type(exc).__name__,message=str(exc));raise
 finally:
  if 'client' in locals():write_json(out/'token_usage_summary.json',token_report(client.format_attempts))
  online=monitor.close()
  offline_report=json.loads((out/'offline_monitor/performance_summary.json').read_text())
  write_json(out/'timing_summary.json',{'offline_seconds':offline_report['elapsed_seconds'],'online_seconds':online['elapsed_seconds'],'processing_total_seconds':offline_report['elapsed_seconds']+online['elapsed_seconds'],'note':'Sum of offline and online elapsed time; excludes waiting for private key and any gap between stages. Offline includes local model service startup. Offline cache reuse is recorded in offline stage timings.','offline_stages':offline_report['by_stage'],'online_stages':online['by_stage'],'offline_gpu':offline_report['overall_gpu'],'online_gpu':online['overall_gpu']})
def launch_qa(key):
 if not isinstance(key,str) or not key.strip():raise ValueError('Missing API key')
 job=json.loads(POINTER.read_text());out=Path(job['output_dir'])
 old=out/'qa_job.json'
 if old.exists():
  previous=json.loads(old.read_text());path=Path('/proc')/str(previous['pid'])/'cmdline'
  if path.exists() and b'cfd_videomme_single.py' in path.read_bytes():raise RuntimeError('QA already running or waiting')
 if (out/'evaluation.json').exists():raise RuntimeError('QA already completed; preserve this run')
 env=dict(os.environ);env['DEEPSEEK_API_KEY']=key
 with (out/'qa.log').open('a') as log:
  process=subprocess.Popen([str(runtime_python()),'-u',str(project_join(ROOT, 'cfd_videomme_single.py')),'qa','--run-dir',str(out)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
 result={'pid':process.pid,'output_dir':str(out),'api_key_saved_to_disk':False}
 write_json(old,result);print('QA worker started; waits for offline indexing if needed. PID:',process.pid);return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('stage',choices=['offline','qa']);p.add_argument('--run-dir',required=True);a=p.parse_args();globals()[a.stage](Path(a.run_dir))
