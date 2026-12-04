"""Independent local visual descriptions; no old memories, options, candidate answers or references."""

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

import json,time,base64,io
from pathlib import Path
from PIL import Image,ImageDraw
from openai import OpenAI
from cfd_consistency_visual_retry import exact_frames
from cfd_long_video_test import ROOT,VIDEO
from cfd_run_monitor import RunMonitor
from cfd_caption_clips import write_json
PROMPT="""Describe only what is directly visible in these two nearby frames from one timestamp of a video. This is independent image description, not question answering or option selection. Do not infer identities, intentions, unseen causes or contents from other timestamps. Be explicit about visible people, environment, structures, objects and poses; if something is unclear, say uncertain. Output one JSON object with exactly scene, people, objects, visible_action, uncertainty. Each value must be a string. Do not add a conclusion about any multiple-choice answer."""
def main():
 output=project_join(ROOT, 'outputs/throne_30min_test')/('independent_timestamp_descriptions_'+str(time.time_ns()));output.mkdir(parents=True)
 monitor=RunMonitor(output).start();rows=[];pictures=[];complete=False
 client=OpenAI(base_url='http://127.0.0.1:8000/v1',api_key='EMPTY',timeout=600,default_headers={'Accept-Encoding':'identity'})
 try:
  for timestamp in [735,795,1215]:
   monitor.question_id=str(timestamp)
   with monitor.span('timestamp_frame_extraction'):frames=exact_frames(VIDEO,[timestamp],1800.131666)
   content=[{'type':'text','text':f'Target timestamp: {timestamp} seconds. '+PROMPT}]
   for frame in frames:
    content.extend([{'type':'text','text':f'Actual frame timestamp: {frame["timestamp"]:.6f} seconds'},{'type':'image_url','image_url':{'url':frame['data_url']}}])
    pictures.append((frame['timestamp'],Image.open(io.BytesIO(base64.b64decode(frame['data_url'].split(',',1)[1]))).convert('RGB')))
   start=time.perf_counter()
   with monitor.span('independent_visual_description'):
    response=client.chat.completions.create(model='qwen3-vl-8b',messages=[{'role':'user','content':content}],response_format={'type':'json_object'},max_tokens=768,temperature=0)
   raw=response.choices[0].message.content
   if response.choices[0].finish_reason!='stop':raise ValueError('Description did not finish normally')
   description=json.loads(raw)
   if set(description)!={'scene','people','objects','visible_action','uncertainty'} or not all(isinstance(v,str) for v in description.values()):raise ValueError('Invalid description schema')
   record={'timestamp_seconds':timestamp,'frame_timestamps':[f['timestamp'] for f in frames],'description':description,'raw_output':raw,'model':response.model,'temperature':0,'api_seconds':time.perf_counter()-start,'usage':response.usage.model_dump(mode='json') if response.usage else None}
   rows.append(record);write_json(output/(str(timestamp)+'.json'),record);print('TIMESTAMP_DESCRIPTION',json.dumps(record,ensure_ascii=False),flush=True)
  # Arrange each timestamp as a column, with the two neighboring frames vertically.
  sheet=Image.new('RGB',(1440,780),'white');draw=ImageDraw.Draw(sheet)
  for index,(timestamp,im) in enumerate(pictures):
   column=index//2;row=index%2;im.thumbnail((476,355));x=column*480;y=row*390
   draw.text((x+8,y+6),f'{timestamp:.3f} s',fill='black');sheet.paste(im,(x,y+28))
  sheet.save(output/'observed_frames.jpg',quality=92)
  report={'scope':'Three independent local-8B timestamp descriptions only. No old memory, options, previous answers or references were included. No new answer selection was performed.','video':str(VIDEO),'frames_submitted':6,'prompt':PROMPT,'rows':rows}
  write_json(output/'descriptions.json',report);complete=True
 finally:
  performance=monitor.close();write_json(output/'progress.json',{'state':'complete' if complete else 'error','completed':len(rows),'total':3,'elapsed_seconds':performance['elapsed_seconds']})
  write_json(project_join(ROOT, 'outputs/throne_30min_test/latest_timestamp_descriptions.json'),{'output_dir':str(output),'state':'complete' if complete else 'error'})
  print('OUTPUT',output,flush=True)
if __name__=='__main__':main()
