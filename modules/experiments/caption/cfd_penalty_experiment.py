"""Matched local captioning experiment; production memory remains untouched."""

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

import argparse,base64,hashlib,io,json,re,time,statistics
from pathlib import Path
import av
from PIL import Image,ImageDraw
from openai import OpenAI
from cfd_caption_clips import write_json
from cfd_run_monitor import RunMonitor
ROOT=Path(str(project_root()))
STARTS=[60,270,750,0,120,600]
PENALTIES=[1.0,1.05,1.1]
def repetition_metrics(text):
 sentences=[re.sub(r'\s+',' ',s).strip().lower() for s in re.split(r'[.!?]+(?:\s+|$)|\n+',text) if s.strip()]
 counts={s:sentences.count(s) for s in set(sentences)}
 return {'sentence_count':len(sentences),'unique_sentences':len(counts),'exact_duplicate_sentence_fraction':(len(sentences)-len(counts))/len(sentences) if sentences else 0,'max_exact_sentence_frequency':max(counts.values(),default=0)}
def get_frames(record):
 targets=record['frame_timestamps'];frames=[]
 with av.open(record['video']) as container:
  stream=container.streams.video[0];stream.thread_type='AUTO'
  container.seek(int(targets[0]/float(stream.time_base)),stream=stream,backward=True,any_frame=False)
  for frame in container.decode(video=0):
   if frame.time is None or float(frame.time)<targets[len(frames)]-1e-6:continue
   if abs(float(frame.time)-targets[len(frames)])>.1:raise ValueError('Sample timestamp differs from baseline')
   img=frame.to_image().convert('RGB');img.thumbnail((448,448));frames.append((targets[len(frames)],img))
   if len(frames)==len(targets):break
 if len(frames)!=30:raise ValueError('Expected 30 original sample frames')
 return frames
def run(out):
 out.mkdir(parents=True,exist_ok=True)
 if (out/'config.json').exists():raise RuntimeError('Use a fresh directory')
 monitor=RunMonitor(out/'monitor',interval=1).start();results=[];started=time.perf_counter()
 client=OpenAI(base_url='http://127.0.0.1:8000/v1',api_key='EMPTY',timeout=600,default_headers={'Accept-Encoding':'identity'})
 write_json(out/'config.json',{'video':'CoPfYGgzCkM','clip_starts':STARTS,'previously_retried_starts':STARTS[:3],'previously_clean_starts':STARTS[3:],'penalties':PENALTIES,'temperature':.7,'top_p':.8,'top_k':20,'seed':42,'max_tokens':2048,'sampling_fps':1,'frame_count':30,'thumbnail_max_size':[448,448],'automatic_retries':False,'order':'Rotate penalty order equally within each clip group; prefix cache effects remain possible.','purpose':'Small diagnostic on selected clips, not a held-out quality benchmark.'})
 try:
  sheet=Image.new('RGB',(6*230,6*190),'white');draw=ImageDraw.Draw(sheet)
  for i,start in enumerate(STARTS):
   record=json.loads((project_join(ROOT, f'cache/CoPfYGgzCkM/clips_original_prompt/clip_{start:06d}.json')).read_text());monitor.question_id=f'clip_{start:06d}'
   with monitor.span('frame_preparation'):frames=get_frames(record)
   content=[{'type':'text','text':record['prompt']}];digests=[]
   for timestamp,img in frames:
    buffer=io.BytesIO();img.save(buffer,format='JPEG');data=buffer.getvalue();digests.append(hashlib.sha256(data).hexdigest())
    content.extend([{'type':'text','text':f'Video timestamp: {timestamp:.2f} seconds'},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(data).decode('ascii')}}])
   write_json(out/f'frames_{start:06d}.json',{'timestamps':record['frame_timestamps'],'jpeg_sha256':digests,'original_prompt_sha256':hashlib.sha256(record['prompt'].encode()).hexdigest()})
   for col,j in enumerate([0,5,10,15,20,25]):
    ts,img=frames[j];small=img.copy();small.thumbnail((224,160));sheet.paste(small,(col*230,i*190+23));draw.text((col*230+3,i*190+3),f'{start}-{start+30}s / {ts:.0f}s',fill='black')
   sheet.save(out/'sampled_frames.jpg')
   order=PENALTIES[i%3:]+PENALTIES[:i%3]
   for penalty in order:
    print('GENERATE',start,penalty,flush=True);begin=time.perf_counter()
    with monitor.span(f'penalty_{penalty}'):
     response=client.chat.completions.create(model='qwen3-vl-8b',messages=[{'role':'user','content':content}],max_tokens=2048,temperature=.7,top_p=.8,seed=42,extra_body={'top_k':20,'repetition_penalty':penalty})
    choice=response.choices[0];text=choice.message.content or '';usage=response.usage.model_dump(mode='json') if response.usage else None
    row={'clip_start':start,'group':'previously_retried' if i<3 else 'previously_clean','repetition_penalty':penalty,'seconds':time.perf_counter()-begin,'finish_reason':choice.finish_reason,'caption':text,'usage':usage,'metrics':repetition_metrics(text)}
    results.append(row);write_json(out/f'clip_{start:06d}_penalty_{penalty}.json',row)
    write_json(out/'progress.json',{'state':'running','completed':len(results),'total':18,'elapsed_seconds':time.perf_counter()-started})
    print('RESULT',start,penalty,round(row['seconds'],2),choice.finish_reason,row['metrics'],flush=True)
  summary=[]
  for penalty in PENALTIES:
   rows=[x for x in results if x['repetition_penalty']==penalty]
   summary.append({'penalty':penalty,'completed':len(rows),'normal_stop':sum(x['finish_reason']=='stop' for x in rows),'hit_token_limit':sum(x['finish_reason']=='length' for x in rows),'total_api_seconds':sum(x['seconds'] for x in rows),'mean_api_seconds':statistics.mean(x['seconds'] for x in rows),'mean_output_tokens':statistics.mean(x['usage']['completion_tokens'] for x in rows),'mean_exact_duplicate_fraction':statistics.mean(x['metrics']['exact_duplicate_sentence_fraction'] for x in rows)})
  write_json(out/'results.json',{'summary':summary,'rows':results,'quality_note':'Finish reason and exact duplication are mechanical indicators, not semantic correctness. Inspect captions against frames for omissions and hallucinations.'})
  write_json(out/'progress.json',{'state':'complete','completed':len(results),'total':18,'elapsed_seconds':time.perf_counter()-started});print('COMPLETE',json.dumps(summary),flush=True)
 except Exception as exc:
  write_json(out/'progress.json',{'state':'error','completed':len(results),'total':18,'error':str(exc)});raise
 finally:monitor.close()
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args();run(Path(a.output))
