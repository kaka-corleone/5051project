"""Fresh online retest of 670-3 with candidate filtering and bounded semantic retry."""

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

import argparse,hashlib,json,os,subprocess,time
from pathlib import Path
from dataclasses import asdict
from openai import OpenAI
from cfd_caption_clips import write_json
from cfd_pipeline import Config,extract_frames
from cfd_monitored_retest import ObservedPipeline
from cfd_json_output import JSONConstrainedClient
from cfd_run_monitor import RunMonitor
from cfd_token_accounting import token_report
ROOT=Path(str(project_root()));POINTER=project_join(ROOT, 'outputs/videomme/latest_localization_retest_job.json')
def run(out,baseline):
 out.mkdir(parents=True,exist_ok=True)
 if (out/'run_config.json').exists():raise RuntimeError('Use a fresh output directory')
 key=os.environ.get('DEEPSEEK_API_KEY')
 if not key:raise RuntimeError('Launch from the notebook using launch(key)')
 selection=json.loads((baseline/'selection.json').read_text());index=json.loads((baseline/'offline_index.json').read_text());q=next(x for x in json.loads((baseline/'questions.json').read_text()) if x['question_id']=='670-3')
 assert 'answer' not in q
 monitor=RunMonitor(out/'monitor',1).start();client=None
 write_json(out/'progress.json',{'state':'running','question_id':q['question_id']})
 try:
  client=JSONConstrainedClient(OpenAI(base_url='https://api.deepseek.com',api_key=key,timeout=600,default_headers={'Accept-Encoding':'identity'}),retries=1)
  client.context_provider=lambda:{'question_id':monitor.question_id,'stage':monitor.stack[-1] if monitor.stack else 'between_stages'}
  def frames(*args,**kwargs):
   with monitor.span('frame_extraction'):return extract_frames(*args,**kwargs)
  config=Config(max_frame_side=896,disable_thinking=True,normalize_question_times=True,require_clip_read=False)
  pipeline=ObservedPipeline(monitor,client,'deepseek-flash',selection['video_path'],index['cache_dir'],project_join(ROOT, 'prompt'),out/'queries',config=config,frame_extractor=frames)
  write_json(out/'run_config.json',{'question_id':'670-3','baseline':str(baseline),'model':'deepseek-flash','config':asdict(config),'offline_index_reused':True,'localization_changes':['only unvisited descriptions in localization prompt','one semantic retry after invalid selection','fallback after retry budget exhausted'],'source_sha256':{f:hashlib.sha256((project_join(ROOT, f)).read_bytes()).hexdigest() for f in ['cfd_pipeline.py','cfd_json_output.py','cfd_localization_retest.py']},'memory_sha256':hashlib.sha256(json.dumps(pipeline.events+pipeline.clips,sort_keys=True).encode()).hexdigest()})
  options={x.split('.',1)[0].strip():x.split('.',1)[1].strip() for x in q['options']};monitor.question_id='670-3'
  with monitor.span('question_total'):
   try:record=pipeline.run(q['question'],options)
   except Exception:record=pipeline.last_record
  if record is None:raise RuntimeError('No question record produced')
  write_json(out/'670-3.json',{'record':record,'format_attempts':client.format_attempts})
  # Load references only after the prediction and its complete trace are saved.
  reference=next(x['answer'] for x in json.loads((project_join(ROOT, 'benchmarks/Video-MME/long10_answers.json')).read_text()) if x['question_id']=='670-3')
  answer=record.get('answer') or {};tokens=token_report(client.format_attempts)
  evaluation={'question_id':'670-3','prediction':answer.get('Answer','No Answer'),'reference':reference,'correct':record.get('error') is None and answer.get('Answer')==reference,'confidence':answer.get('Confidence'),'reason':answer.get('Reason'),'termination':record.get('termination'),'error':record.get('error'),'seconds':record['elapsed_seconds'],'explored_event_ids':record['explored_event_ids'],'all_explored_ids_unique':len(record['explored_event_ids'])==len(set(record['explored_event_ids'])),'selection_rejections':[x for x in record['trace'] if x['role']=='localization_selection_rejected'],'frames_extracted':record['frames_extracted'],'token_usage':tokens['overall']}
  write_json(out/'evaluation.json',evaluation);print('EVALUATION',json.dumps(evaluation,ensure_ascii=False),flush=True)
  write_json(out/'progress.json',{'state':'complete','question_id':'670-3','correct':evaluation['correct'],'flow_error':evaluation['error']})
 except Exception as exc:
  write_json(out/'progress.json',{'state':'error','error_type':type(exc).__name__});raise
 finally:
  if client is not None:write_json(out/'token_usage_summary.json',token_report(client.format_attempts))
  monitor.close()
def launch(key):
 if not isinstance(key,str) or not key.strip():raise ValueError('Missing API key')
 if POINTER.exists():
  old=json.loads(POINTER.read_text());p=Path('/proc')/str(old['pid'])/'cmdline'
  if p.exists() and b'cfd_localization_retest.py' in p.read_bytes():raise RuntimeError('Retest already running')
 baseline=Path(json.loads((project_join(ROOT, 'outputs/videomme/latest_single_job.json')).read_text())['output_dir'])
 assert json.loads((baseline/'selection.json').read_text())['videoID']=='P6Q7bQTnrjk'
 out=project_join(ROOT, 'outputs/videomme')/('localization_guard_670_3_'+str(time.time_ns()));out.mkdir(parents=True)
 env=dict(os.environ);env['DEEPSEEK_API_KEY']=key
 with (out/'run.log').open('w') as log:
  process=subprocess.Popen([str(runtime_python()),'-u',str(project_join(ROOT, 'cfd_localization_retest.py')),'--output',str(out),'--baseline',str(baseline)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
 job={'pid':process.pid,'output_dir':str(out),'baseline':str(baseline),'api_key_saved_to_disk':False};write_json(POINTER,job);print('Started 670-3 retest PID:',process.pid);return job
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--baseline',required=True);a=p.parse_args();run(Path(a.output),Path(a.baseline))
