"""One bounded consistency-triggered visual retry; frozen candidates, no answer-key leakage."""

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

import json,time,os,math,base64,io
from pathlib import Path
import av
from openai import OpenAI
from cfd_pipeline import CFDPipeline,Config
from cfd_long_video_test import ROOT,CACHE,VIDEO,ANSWERS,RoutedClient
from cfd_json_output import JSONConstrainedClient
from cfd_time_normalization import normalize_question_times
from cfd_run_monitor import RunMonitor
from cfd_caption_clips import write_json
CHECK_PROMPT="""You check consistency between an Answer option and its Reason, not solve the question anew.
Compare the supplied question, options and candidate dictionary. If Reason concludes a different option or describes a sequence incompatible with the selected option, mark consistent=false.
Do not invent facts or use outside knowledge. Internal consistency does not establish factual grounding.
Return exactly a JSON object: consistent (boolean), Reason (string), disputed_times_seconds (list of numbers from allowed_question_times_seconds only).
Example format: {"consistent":true,"Reason":"The option agrees with its explanation.","disputed_times_seconds":[]}.
For a contradiction, identify conflicting option elements and relevant allowed times; do not output a replacement answer.
"""
def validate_check(result,allowed):
 if set(result)!={'consistent','Reason','disputed_times_seconds'}:raise ValueError('Invalid checker keys')
 if type(result['consistent']) is not bool or not isinstance(result['Reason'],str) or not isinstance(result['disputed_times_seconds'],list):raise ValueError('Invalid checker types')
 for t in result['disputed_times_seconds']:
  if type(t) not in (int,float) or not math.isfinite(t) or not any(abs(t-x)<1e-6 for x in allowed):raise ValueError('Checker selected time outside question anchors')
 return result

def targets_for(anchors,duration,max_frames=8):
 anchors=list(dict.fromkeys(anchors))
 if not anchors or len(anchors)>max_frames:raise ValueError('No explicit times or too many for frame budget')
 if any(not 0<=x<duration for x in anchors):raise ValueError('Question time outside video')
 offsets=[0,.5] if 2*len(anchors)<=max_frames else [0]
 return [(t,min(t+offset,duration-1e-5)) for t in anchors for offset in offsets]

def exact_frames(video,anchors,duration,max_frames=8):
 result=[];targets=targets_for(anchors,duration,max_frames)
 with av.open(str(video)) as container:
  stream=container.streams.video[0];stream.thread_type='AUTO'
  origin=float(stream.start_time*stream.time_base) if stream.start_time is not None else float(next(f for f in container.decode(video=0) if f.time is not None).time)
  for anchor,target in targets:
   container.seek(int((target+origin)/float(stream.time_base)),stream=stream,backward=True,any_frame=False)
   frame=next((f for f in container.decode(video=0) if f.time is not None and float(f.time)-origin>=target-1e-7),None)
   if frame is None:raise ValueError('No frame at requested time')
   timestamp=float(frame.time)-origin
   if not 0<=timestamp-target<=1.0:raise ValueError('Frame misses requested time window')
   im=frame.to_image().convert('RGB');im.thumbnail((896,896));buf=io.BytesIO();im.save(buf,format='JPEG',quality=90)
   result.append({'timestamp':timestamp,'question_anchor':anchor,'requested_timestamp':target,'data_url':'data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode()})
 return result

def check(pipeline,question,options,candidate,allowed,state):
 prompt=CHECK_PROMPT+'\n'+json.dumps({'question':question,'options':options,'candidate':candidate,'allowed_question_times_seconds':allowed},ensure_ascii=False)
 return validate_check(pipeline._call('consistency_check',prompt,state),allowed)

def run(client,output,baseline):
 output=Path(output);output.mkdir(parents=True,exist_ok=True)
 if (output/'progress.json').exists():raise ValueError('Use a fresh output directory')
 monitor=RunMonitor(output).start();records=[];complete=False
 try:
  with monitor.span('initialization'):
   wrapped=JSONConstrainedClient(client,retries=1)
   pipeline=CFDPipeline(wrapped,'deepseek-flash',VIDEO,CACHE,project_join(ROOT, 'prompt'),output/'queries',config=Config(max_frame_side=896,disable_thinking=True,normalize_question_times=True))
   write_json(output/'run_config.json',{'baseline':str(baseline),'question_ids':['Q15','Q16'],'max_visual_retries':1,'max_frames_per_question':8,'frame_strategy':'Up to two nearby frames per explicit question time, absolute video-relative timestamps; no semantic event search.','scope':'Frozen-candidate recovery experiment; historical full-suite score unchanged.'})
  for qid in ['Q15','Q16']:
   monitor.question_id=qid;state={'trace':[],'frames_submitted':0};frames=[]
   original=json.loads((Path(baseline)/(qid+'.json')).read_text())['record'];candidate=original['answer']
   question,conversions=normalize_question_times(original['question']);allowed=[x['seconds'] for x in conversions]
   row={'id':qid,'question':original['question'],'original_answer':candidate,'time_conversions':conversions,'visual_retry_count':0,'error':None};start=time.perf_counter()
   try:
    with monitor.span('consistency_check_before'):before=check(pipeline,question,original['options'],candidate,allowed,state)
    row['check_before']=before
    if before['consistent']:row.update(final_answer=candidate,status='consistent_no_retry')
    else:
     with monitor.span('timestamp_frame_extraction'):frames=exact_frames(VIDEO,allowed,pipeline.duration)
     row['visual_retry_count']=1
     text=question+'\nOptions:\n'+'\n'.join(k+'. '+v for k,v in original['options'].items())
     text+='\nA prior candidate had an answer-explanation contradiction. Re-evaluate from the timestamped visual evidence. Do not merely rewrite an explanation to defend a previous answer. If exact scenes are unclear, return No Answer.'
     with monitor.span('visual_reanswer'):revised=pipeline._answer('visual_reanswer',text,original['options'],{},frames,state)
     row['revised_answer']=revised
     with monitor.span('consistency_check_after'):after=check(pipeline,question,original['options'],revised,allowed,state)
     row['check_after']=after
     if after['consistent']:row.update(final_answer=revised,status='rechecked')
     else:row.update(final_answer={'Confidence':False,'Answer':'No Answer','Time Period':'No Time','Reason':'Contradiction remained after one visual retry.'},status='abstained_after_retry')
   except Exception as exc:
    row.update(status='error',error={'type':type(exc).__name__,'message':str(exc) if isinstance(exc,ValueError) else 'API/runtime failure'},final_answer={'Confidence':False,'Answer':'No Answer','Time Period':'No Time','Reason':'Verification failed.'})
   row.update(trace=state['trace'],frames_submitted=state['frames_submitted'],frame_targets=[{k:v for k,v in f.items() if k!='data_url'} for f in frames],elapsed_seconds=time.perf_counter()-start)
   records.append(row);write_json(output/(qid+'.json'),row);write_json(output/'progress.json',{'state':'running','completed':len(records),'total':2})
   print('CONSISTENCY_RETRY',qid,row['status'],row['final_answer']['Answer'],flush=True)
  monitor.question_id=None
  refs=json.loads(ANSWERS.read_text())
  for row in records:
   row['reference_answer']=refs[row['id']]['answer'];row['original_correct']=row['original_answer']['Answer']==row['reference_answer'];row['final_correct']=not row['error'] and row['final_answer']['Answer']==row['reference_answer']
  report={'state':'complete','tested':len(records),'original_correct':sum(x['original_correct'] for x in records),'final_correct':sum(x['final_correct'] for x in records),'frames_submitted':sum(x['frames_submitted'] for x in records),'visual_retries':sum(x['visual_retry_count'] for x in records),'rows':records,'caveat':'Checker can miss contradictions or approve factually wrong but consistent answers. Two frozen cases only; not a full-suite score.'}
  write_json(output/'evaluation.json',report);write_json(output/'format_attempts.json',wrapped.format_attempts);complete=True
  print('RECOVERY_SUMMARY',json.dumps({k:v for k,v in report.items() if k!='rows'}),flush=True)
  return report
 finally:
  performance=monitor.close();write_json(output/'progress.json',{'state':'complete' if complete else 'error','completed':len(records),'total':2,'elapsed_seconds':performance['elapsed_seconds']})
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--baseline',required=True);a=p.parse_args()
 key=os.environ.get('DEEPSEEK_API_KEY')
 if not key:raise SystemExit('Launch from notebook private key entry')
 local=OpenAI(base_url='http://127.0.0.1:8000/v1',api_key='EMPTY',timeout=600,default_headers={'Accept-Encoding':'identity'})
 text=OpenAI(base_url='https://api.deepseek.com',api_key=key,timeout=600,default_headers={'Accept-Encoding':'identity'})
 run(RoutedClient(text,'deepseek-flash',local),a.output,a.baseline)
