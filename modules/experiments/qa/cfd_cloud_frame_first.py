"""Q15 frame-first online multimodal experiment. Direct DeepSeek image inputs; no local captioning."""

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

import json,os,time
from pathlib import Path
from openai import OpenAI
from cfd_long_video_test import ROOT,VIDEO,QUESTIONS,ANSWERS
from cfd_consistency_visual_retry import exact_frames,CHECK_PROMPT,validate_check
from cfd_pipeline import normalize_template,fill_template,validate_answer
from cfd_time_normalization import normalize_question_times
from cfd_run_monitor import RunMonitor
from cfd_caption_clips import write_json

def image_content(frames):
 result=[]
 for frame in frames:
  result.extend([{'type':'text','text':f'Video-relative timestamp: {frame["timestamp"]:.6f} seconds'},{'type':'image_url','image_url':{'url':frame['data_url'],'detail':'high'}}])
 return result

def call_json(client,stage,content,trace,max_tokens=2048):
 for attempt in range(2):
  started=time.perf_counter()
  response=client.chat.completions.create(model='deepseek-flash',messages=[{'role':'system','content':'Follow the task below. Return exactly one JSON object, no Markdown or surrounding text. JSON time intervals must use arrays, not Python tuples.'},{'role':'user','content':content}],response_format={'type':'json_object'},max_tokens=max_tokens,extra_body={'thinking':{'type':'disabled'}})
  choice=response.choices[0];raw=choice.message.content or ''
  trace.append({'stage':stage,'attempt':attempt+1,'seconds':time.perf_counter()-started,'actual_model':response.model,'images_sent':sum(x.get('type')=='image_url' for x in content),'raw_output':raw,'finish_reason':choice.finish_reason,'usage':response.usage.model_dump(mode='json') if response.usage else None})
  try:
   if choice.finish_reason!='stop':raise ValueError('Response did not finish normally')
   result=json.loads(raw)
   if not isinstance(result,dict):raise ValueError('Expected a JSON object')
   return result
  except (ValueError,TypeError):
   if attempt==1:raise

def run(client,output):
 output=Path(output);output.mkdir(parents=True,exist_ok=True)
 if (output/'progress.json').exists():raise ValueError('Use a fresh output directory')
 monitor=RunMonitor(output).start();trace=[];complete=False
 try:
  with monitor.span('initialization'):
   q=next(q for q in json.loads(QUESTIONS.read_text()) if q['id']=='Q15')
   question,conversions=normalize_question_times(q['question']);targets=[c['seconds'] for c in conversions]
   write_json(output/'run_config.json',{'question_id':'Q15','model':'deepseek-flash','image_destination':'https://api.deepseek.com','old_memory_used':False,'old_descriptions_used':False,'previous_answers_used':False,'local_visual_model_used':False,'official_vision_reference':'https://api-docs.deepseek.com/guides/vision/','scope':'Targeted frame-first multimodal diagnostic, not the original full CFD story-first loop or a 20-question score.'})
  monitor.question_id='Q15'
  with monitor.span('timestamp_frame_extraction'):frames=exact_frames(VIDEO,targets,1800.131666)
  write_json(output/'frame_manifest.json',[{k:v for k,v in f.items() if k!='data_url'} for f in frames])
  descriptions=[]
  for target in targets:
   group=[f for f in frames if f['question_anchor']==target]
   prompt='Describe only what is directly visible in these two nearby frames from ONE timestamp. Do not infer identities or unseen events. No other timestamp is provided. Return JSON with scene, people, objects, visible_action, uncertainty, each a concise string. Do not choose an answer option.'
   with monitor.span('cloud_observation_'+str(target)):
    description=call_json(client,'observe_'+str(target),[{'type':'text','text':prompt}]+image_content(group),trace,max_tokens=1024)
   if set(description)!={'scene','people','objects','visible_action','uncertainty'} or not all(isinstance(v,str) for v in description.values()):raise ValueError('Invalid observation fields')
   descriptions.append({'timestamp_seconds':target,'frame_timestamps':[f['timestamp'] for f in group],'description':description})
   write_json(output/'fresh_observations.json',descriptions)
   print('CLOUD_OBSERVATION',target,json.dumps(description,ensure_ascii=False),flush=True)
  memory='\n\n'.join(f'[{min(x["frame_timestamps"]):.6f}, {max(x["frame_timestamps"]):.6f}] seconds\n'+json.dumps(x['description'],ensure_ascii=False) for x in descriptions)
  text=question+'\nOptions:\n'+'\n'.join(k+'. '+v for k,v in q['options'].items())
  template=normalize_template((project_join(ROOT, 'prompt/answer_prompt_original.txt')).read_text())
  prompt=fill_template(template,{'{Current Memory List (Time Period + Content Description)}':memory,'{Question and Options}':text})
  prompt+='\nFor this frame-first test, the attached timestamped images are direct evidence and can be used alongside the fresh observations above. The earlier restriction to descriptions alone does not exclude these attached images. Recheck that the selected letter maps to the actual supplied option text. Keep the four required answer fields, with JSON arrays for time intervals.'
  with monitor.span('cloud_multimodal_answer'):
   answer=validate_answer(call_json(client,'multimodal_answer',[{'type':'text','text':prompt}]+image_content(frames),trace),q['options'],1800.131666)
  write_json(output/'prediction.json',answer)
  check_prompt=CHECK_PROMPT+'\n'+json.dumps({'question':question,'options':q['options'],'candidate':answer,'allowed_question_times_seconds':targets},ensure_ascii=False)
  with monitor.span('consistency_review'):
   review=validate_check(call_json(client,'consistency_review',[{'type':'text','text':check_prompt}],trace),targets)
  write_json(output/'consistency_review.json',review)
  # Never expose reference answers to inference; only read them after saved predictions and review.
  ref=json.loads(ANSWERS.read_text())['Q15']['answer']
  report={'id':'Q15','answer':answer,'reference_answer':ref,'correct':answer['Answer']==ref,'review':review,'needs_review':not review['consistent'],'fresh_observations':descriptions,'unique_frames':len(frames),'images_submitted':sum(x['images_sent'] for x in trace),'api_calls':len(trace),'all_inference_models':sorted({x['actual_model'] for x in trace}),'scope':'DeepSeek directly views timestamped images, generates independent observations, then answers from fresh observations plus original frames. No old memory, old model outputs, or reference answers were provided. Isolated diagnostic, not full-suite accuracy.'}
  write_json(output/'evaluation.json',report);complete=True
  print('CLOUD_FRAME_FIRST_RESULT',json.dumps({k:v for k,v in report.items() if k!='fresh_observations'},ensure_ascii=False),flush=True)
  return report
 finally:
  write_json(output/'trace.json',trace);perf=monitor.close();write_json(output/'progress.json',{'state':'complete' if complete else 'error','elapsed_seconds':perf['elapsed_seconds']})
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args()
 key=os.environ.get('DEEPSEEK_API_KEY')
 if not key:raise SystemExit('Use private notebook key launcher')
 run(OpenAI(base_url='https://api.deepseek.com',api_key=key,timeout=600,default_headers={'Accept-Encoding':'identity'}),a.output)
