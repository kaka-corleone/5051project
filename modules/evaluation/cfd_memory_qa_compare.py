"""Same official questions, same QA pipeline; compare uniform and KTV complete memories."""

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

import os,sys,json,time,subprocess,hashlib
from pathlib import Path
from dataclasses import asdict
ROOT=Path(str(project_root()))
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
def prepare():
 from cfd_caption_clips import write_json
 from cfd_pipeline import CFDPipeline,Config
 baseline=Path(json.loads((project_join(ROOT, 'outputs/videomme/latest_fallback_ab_job.json')).read_text())['output_dir'])
 ktv=Path(json.loads((project_join(ROOT, 'outputs/videomme/latest_ktv_offline_job.json')).read_text())['output_dir'])
 sources={'uniform1fps':json.loads((baseline/'offline_index.json').read_text()),'ktv':json.loads((ktv/'offline_index.json').read_text())}
 video=project_join(ROOT, 'benchmarks/Video-MME/videos/LqaSTy0swNE.mp4')
 config=Config(max_frame_side=896,disable_thinking=True,normalize_question_times=True,require_clip_read=False)
 indexes={}
 for condition,source in sources.items():
  cache=Path(source['cache_dir']);probe=CFDPipeline(None,'deepseek-flash',video,cache,project_join(ROOT, 'prompt'),project_join(ROOT, 'outputs/unused_comparison_probe'),config=config)
  assert len(probe.events)==16 and len(probe.clips)==62
  indexes[condition]={'cache_dir':str(cache),'event_count':16,'clip_count':62,'memory_sha256':{str(f.relative_to(cache)):hashlib.sha256(f.read_bytes()).hexdigest() for pattern in ['events_original_prompt/event_*.json','clips_original_prompt/clip_*.json'] for f in sorted(cache.glob(pattern))}}
 questions=[q for q in json.loads((project_join(ROOT, 'benchmarks/Video-MME/long10_questions.json')).read_text()) if q['videoID']=='LqaSTy0swNE']
 assert len(questions)==3 and all('answer' not in q for q in questions)
 out=project_join(ROOT, 'outputs/videomme')/('memory_qa_compare_'+str(time.time_ns()));out.mkdir()
 write_json(out/'config.json',{'video':str(video),'videoID':'LqaSTy0swNE','model':'deepseek-flash','vision_model':'deepseek-flash','qa_config':asdict(config),'indexes':indexes,'memory_first':True,'force_both_memory_tracks':False,'external_subtitles':False,'audio_input':False,'question_count':3,'condition_order':'Alternate by question: uniform/ktv, ktv/uniform, uniform/ktv','source_hashes':{n:hashlib.sha256((project_join(ROOT, n)).read_bytes()).hexdigest() for n in ['cfd_pipeline.py','cfd_json_output.py',Path(__file__).name]},'limitations':'One video and three official questions, one run per condition; cloud generation may vary. Full pipeline includes conditional visual retrieval, so accuracy is not a pure text-memory-only metric.'})
 write_json(out/'questions.json',questions);return out

def worker(out):
 from openai import OpenAI
 from cfd_pipeline import CFDPipeline,Config,extract_frames
 from cfd_json_output import JSONConstrainedClient
 from cfd_token_accounting import token_report
 from cfd_caption_clips import write_json
 from cfd_run_monitor import RunMonitor
 cfg=json.loads((out/'config.json').read_text());questions=json.loads((out/'questions.json').read_text());total=len(questions)*len(cfg['indexes']);monitor=RunMonitor(out/'monitor',1).start();current={};clients={};pipelines={};predictions={};origin=time.perf_counter()
 def status(state,**kw):write_json(out/'status.json',dict(state=state,elapsed_seconds=time.perf_counter()-origin,**kw))
 class MonitoringMixin:
  def _answer(self,role,*args,**kwargs):
   with monitor.span(role):return super()._answer(role,*args,**kwargs)
  def _localize(self,*args,**kwargs):
   with monitor.span('localization'):return super()._localize(*args,**kwargs)
  def _route(self,*args,**kwargs):
   with monitor.span('router'):return super()._route(*args,**kwargs)
  def _call(self,role,*args,**kwargs):
   if role in ['scope_classification','scope_check']:
    with monitor.span(role):return super()._call(role,*args,**kwargs)
   return super()._call(role,*args,**kwargs)
 class Observed(MonitoringMixin,CFDPipeline):pass
 from cfd_evidence_scope import ScopeGuardPipeline
 class GuardedObserved(MonitoringMixin,ScopeGuardPipeline):pass
 def frames(*args,**kwargs):
  with monitor.span('frame_extraction'):return extract_frames(*args,**kwargs)
 try:
  status('running',completed=0,total=total)
  for condition,index in cfg['indexes'].items():
   client=JSONConstrainedClient(OpenAI(base_url='https://api.deepseek.com',api_key=os.environ['DEEPSEEK_API_KEY'],timeout=600,default_headers={'Accept-Encoding':'identity'}),retries=1)
   client.context_provider=lambda:{'condition':current.get('condition'),'question_id':current.get('question_id'),'stage':monitor.stack[-1] if monitor.stack else None}
   clients[condition]=client;predictions[condition]={}
   pipeline_class=GuardedObserved if condition in cfg.get('scope_guard_conditions',[]) else Observed
   pipelines[condition]=pipeline_class(client,cfg['model'],cfg['video'],index['cache_dir'],project_join(ROOT, 'prompt'),out/condition/'queries',config=Config(**cfg['qa_config']),frame_extractor=frames)
  for i,q in enumerate(questions):
   conditions=list(cfg['indexes']);order=conditions if i%2==0 else conditions[::-1]
   options={x.split('.',1)[0].strip():x.split('.',1)[1].strip() for x in q['options']};assert set(options)==set('ABCD')
   for condition in order:
    qid=q['question_id'];current.update(condition=condition,question_id=qid);monitor.question_id=condition+':'+qid;client=clients[condition];before=len(client.format_attempts);pipeline=pipelines[condition];directory=out/condition;directory.mkdir(exist_ok=True)
    print('QUESTION',condition,qid,flush=True);started=time.perf_counter()
    with monitor.span('question_total'):
     try:record=pipeline.run(q['question'],options)
     except Exception as exc:
      record=pipeline.last_record
      if not record:record={'error':str(exc),'answer':None,'termination':'uncaught_exception'}
    record['comparison_elapsed_seconds']=time.perf_counter()-started;predictions[condition][qid]=record
    write_json(directory/(qid+'.json'),{'record':record,'format_attempts':client.format_attempts[before:]})
    write_json(directory/'json_format_attempts.json',client.format_attempts);write_json(directory/'token_usage_summary.json',token_report(client.format_attempts))
    status('running',completed=sum(len(v) for v in predictions.values()),total=total,condition=condition,question_id=qid)
  # Load references only once all six predictions have been generated and saved.
  references={x['question_id']:x['answer'] for x in json.loads((project_join(ROOT, 'benchmarks/Video-MME/long10_answers.json')).read_text())}
  evaluation={'videoID':cfg['videoID'],'conditions':{},'paired_questions':[],'scoring':'Exact option match; errors and abstentions count as incorrect.'}
  for condition,records in predictions.items():
   rows=[]
   for q in questions:
    qid=q['question_id'];r=records[qid];a=r.get('answer') or {};actual=a.get('Answer','No Answer');error=r.get('error')
    rows.append({'question_id':qid,'prediction':actual,'reference':references[qid],'correct':not error and actual==references[qid],'error':error,'confidence':a.get('Confidence'),'reason':a.get('Reason'),'time_period':a.get('Time Period'),'termination':r.get('termination'),'seconds':r['comparison_elapsed_seconds'],'frames_extracted':r.get('frames_extracted',0)})
   tokens=token_report(clients[condition].format_attempts)
   evaluation['conditions'][condition]={'tested':len(rows),'correct':sum(r['correct'] for r in rows),'accuracy':sum(r['correct'] for r in rows)/len(rows),'errors':sum(bool(r['error']) for r in rows),'question_seconds':sum(r['seconds'] for r in rows),'token_usage':tokens['overall'],'rows':rows}
  for q in questions:
   qid=q['question_id'];evaluation['paired_questions'].append({'question_id':qid,**{c:next(r for r in v['rows'] if r['question_id']==qid) for c,v in evaluation['conditions'].items()}})
  write_json(out/'evaluation.json',evaluation);status('complete',completed=total,total=total,summary={c:{k:v[k] for k in ['tested','correct','accuracy','errors']} for c,v in evaluation['conditions'].items()});print('COMPLETE',json.dumps(evaluation,ensure_ascii=False),flush=True)
 except Exception as exc:status('error',error_type=type(exc).__name__,message=str(exc));raise
 finally:
  for c,client in clients.items():
   directory=out/c;directory.mkdir(exist_ok=True);write_json(directory/'json_format_attempts.json',client.format_attempts);write_json(directory/'token_usage_summary.json',token_report(client.format_attempts))
  monitor.close()

def launch(key):
 if not isinstance(key,str) or not key.strip():raise ValueError('Missing private API key')
 pointer=project_join(ROOT, 'outputs/videomme/latest_memory_qa_compare.json')
 if pointer.exists():
  previous=json.loads(pointer.read_text());cmd=Path('/proc')/str(previous['pid'])/'cmdline'
  if cmd.exists() and b'cfd_memory_qa_compare.py' in cmd.read_bytes():raise RuntimeError('QA comparison is already running')
 out=prepare();env=dict(os.environ);env['DEEPSEEK_API_KEY']=key
 with (out/'worker.log').open('w') as log:
  proc=subprocess.Popen([str(runtime_python()),'-u',str(Path(__file__).resolve()),'worker',str(out)],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 job={'pid':proc.pid,'output_dir':str(out),'key_saved_to_disk':False};(project_join(ROOT, 'outputs/videomme/latest_memory_qa_compare.json')).write_text(json.dumps(job,indent=2));print('QA comparison started:',job);return job
def launch_clip_retest(key):
 from cfd_caption_clips import write_json
 if not isinstance(key,str) or not key.strip():raise ValueError('Missing private API key')
 pointer=project_join(ROOT, 'outputs/videomme/latest_memory_qa_clip_retest.json')
 if pointer.exists():
  previous=json.loads(pointer.read_text());cmd=Path('/proc')/str(previous['pid'])/'cmdline'
  if cmd.exists() and b'cfd_memory_qa_compare.py' in cmd.read_bytes():raise RuntimeError('Retest already running')
 source=Path(json.loads((project_join(ROOT, 'outputs/videomme/latest_memory_qa_compare.json')).read_text())['output_dir'])
 cfg=json.loads((source/'config.json').read_text());cfg['indexes']={'ktv':cfg['indexes']['ktv']};cfg['qa_config']['require_clip_read']=True;cfg['force_both_memory_tracks']=True;cfg['question_count']=1;cfg['condition_order']='KTV only; 767-3 only';cfg['test_purpose']='Require at least one fine-memory retrieval before accepting a confident answer. Localization remains model-selected; no target event or answer injected.'
 cfg['source_hashes'][Path(__file__).name]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
 questions=[q for q in json.loads((source/'questions.json').read_text()) if q['question_id']=='767-3'];assert len(questions)==1 and 'answer' not in questions[0]
 out=project_join(ROOT, 'outputs/videomme')/('ktv_q3_clip_retest_'+str(time.time_ns()));out.mkdir();write_json(out/'config.json',cfg);write_json(out/'questions.json',questions)
 env=dict(os.environ);env['DEEPSEEK_API_KEY']=key
 with (out/'worker.log').open('w') as log:
  proc=subprocess.Popen([str(runtime_python()),'-u',str(Path(__file__).resolve()),'worker',str(out)],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 job={'pid':proc.pid,'output_dir':str(out),'key_saved_to_disk':False};write_json(pointer,job);print('KTV Q3 fine-memory retest started:',job);return job

def launch_scope_ab(key):
 from cfd_caption_clips import write_json
 if not isinstance(key,str) or not key.strip():raise ValueError('Missing private API key')
 pointer=project_join(ROOT, 'outputs/videomme/latest_scope_guard_ab.json')
 if pointer.exists():
  old=json.loads(pointer.read_text());cmd=Path('/proc')/str(old['pid'])/'cmdline'
  if cmd.exists() and b'cfd_memory_qa_compare.py' in cmd.read_bytes():raise RuntimeError('Scope A/B is already running')
 source=Path(json.loads((project_join(ROOT, 'outputs/videomme/latest_memory_qa_compare.json')).read_text())['output_dir'])
 cfg=json.loads((source/'config.json').read_text());index=cfg['indexes']['ktv'];cfg['indexes']={'ktv_default':index,'ktv_scope_guard':index};cfg['scope_guard_conditions']=['ktv_scope_guard'];cfg['qa_config']['require_clip_read']=False;cfg['force_both_memory_tracks']=False;cfg['question_count']=3
 cfg['condition_order']='Interleaved by question; alternate default/guard order';cfg['test_purpose']='Fresh KTV default vs scope-aware stopping, identical complete memories and questions. Guard classifies scope without answer; only global comparisons require a fine-memory pass and evidence-scope audit. No target event, expected answer or question-specific rule supplied.'
 cfg['source_hashes'].update({n:hashlib.sha256((project_join(ROOT, n)).read_bytes()).hexdigest() for n in ['cfd_memory_qa_compare.py','cfd_evidence_scope.py']})
 questions=json.loads((source/'questions.json').read_text());assert len(questions)==3 and all('answer' not in q for q in questions)
 out=project_join(ROOT, 'outputs/videomme')/('ktv_scope_guard_ab_'+str(time.time_ns()));out.mkdir();write_json(out/'config.json',cfg);write_json(out/'questions.json',questions)
 env=dict(os.environ);env['DEEPSEEK_API_KEY']=key
 with (out/'worker.log').open('w') as log:
  proc=subprocess.Popen([str(runtime_python()),'-u',str(Path(__file__).resolve()),'worker',str(out)],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 job={'pid':proc.pid,'output_dir':str(out),'key_saved_to_disk':False};write_json(pointer,job);print('KTV scope stopping A/B started:',job);return job

def launch_contract_retest(key):
 from cfd_caption_clips import write_json
 if not isinstance(key,str) or not key.strip():raise ValueError('Missing private API key')
 pointer=project_join(ROOT, 'outputs/videomme/latest_answer_contract_retest.json')
 if pointer.exists():
  prior=json.loads(pointer.read_text());cmd=Path('/proc')/str(prior['pid'])/'cmdline'
  if cmd.exists() and b'cfd_memory_qa_compare.py' in cmd.read_bytes():raise RuntimeError('Contract retest is already running')
 source=Path(json.loads((project_join(ROOT, 'outputs/videomme/latest_scope_guard_ab.json')).read_text())['output_dir'])
 cfg=json.loads((source/'config.json').read_text());cfg['indexes']={'ktv_scope_guard':cfg['indexes']['ktv_scope_guard']};cfg['scope_guard_conditions']=['ktv_scope_guard'];cfg['question_count']=3;cfg['condition_order']='Three official questions in original order, KTV+scope guard only'
 cfg['test_purpose']='Retest extra-answer-field filtering, loop counters and stage-specific final fallback using the same KTV memories, QA settings, scope guard and questions. No answer or target event is injected; references loaded after all three predictions are saved.'
 cfg['source_hashes'].update({n:hashlib.sha256((project_join(ROOT, n)).read_bytes()).hexdigest() for n in ['cfd_pipeline.py','cfd_json_output.py','cfd_memory_qa_compare.py','cfd_evidence_scope.py']});cfg['previous_evaluation']=str(source/'evaluation.json')
 questions=json.loads((source/'questions.json').read_text());assert len(questions)==3 and all('answer' not in q for q in questions)
 out=project_join(ROOT, 'outputs/videomme')/('answer_contract_retest_'+str(time.time_ns()));out.mkdir();write_json(out/'config.json',cfg);write_json(out/'questions.json',questions)
 env=dict(os.environ);env['DEEPSEEK_API_KEY']=key
 with (out/'worker.log').open('w') as log:
  proc=subprocess.Popen([str(runtime_python()),'-u',str(Path(__file__).resolve()),'worker',str(out)],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 job={'pid':proc.pid,'output_dir':str(out),'key_saved_to_disk':False};write_json(pointer,job);print('Three-question contract retest started:',job);return job

if __name__=='__main__':worker(Path(sys.argv[2]))
