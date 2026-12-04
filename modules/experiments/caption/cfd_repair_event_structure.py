"""Bounded image-grounded structure repair for one event, retaining the original response."""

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
import json,base64,io,time,hashlib,subprocess,os
import av
from openai import OpenAI
from cfd_caption_clips import caption_request,write_json
from cfd_run_monitor import RunMonitor
ROOT=Path(str(project_root()))
def main():
 job=json.loads((project_join(ROOT, 'outputs/videomme/latest_single_job.json')).read_text());out=Path(job['output_dir']);selection=json.loads((out/'selection.json').read_text());project=Path(selection['offline_project_root']);base=project/'cache'/job['videoID'];manifest=json.loads((base/'segmentation/manifest.json').read_text());cache=base/'experiments'/manifest['config_id'];folder=cache/'events_original_prompt';path=folder/'event_0021.json';original=json.loads(path.read_text())
 assert 'ANCHOR_MOMENTS' not in original['caption']
 diagnostics=folder/'_diagnostics';diagnostics.mkdir(exist_ok=True);backup=diagnostics/'event_0021_before_required_section_repair.json'
 if backup.exists():raise RuntimeError('Structure repair was already attempted')
 write_json(backup,original);monitor=RunMonitor(out/'structure_repair_monitor',1).start();started=time.perf_counter()
 try:
  with monitor.span('event_structure_repair'):
   targets=original['frame_timestamps'];frames=[]
   with av.open(original['video']) as container:
    stream=container.streams.video[0];stream.thread_type='AUTO';origin=float(manifest['video_metadata']['timestamp_origin']);container.seek(int((targets[0]+origin)/float(stream.time_base)),stream=stream,backward=True,any_frame=False)
    for frame in container.decode(video=0):
     if frame.time is None:continue
     timestamp=float(frame.time)-origin
     if timestamp<targets[len(frames)]-1e-6:continue
     if abs(timestamp-targets[len(frames)])>.1:raise ValueError('Repair frames differ from original timestamps')
     img=frame.to_image().convert('RGB');img.thumbnail((448,448));frames.append((targets[len(frames)],img))
     if len(frames)==len(targets):break
   if len(frames)!=len(targets):raise ValueError('Missing original frames')
   prompt=original['prompt']+'\n\nOutput completeness correction: The previous response omitted ANCHOR_MOMENTS. Produce the complete event profile with every required section, including ANCHOR_MOMENTS with BEGIN, MIDDLE, and END observations from the supplied chronological frames. Preserve the original observation-only rules. Do not substitute TAGS for anchor moments.'
   content=[{'type':'text','text':prompt}]
   for timestamp,img in frames:
    buffer=io.BytesIO();img.save(buffer,format='JPEG');content.extend([{'type':'text','text':f'Video timestamp: {timestamp:.2f} seconds'},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(buffer.getvalue()).decode('ascii')}}])
   client=OpenAI(base_url='http://127.0.0.1:8000/v1',api_key='EMPTY',timeout=600,default_headers={'Accept-Encoding':'identity'})
   required=['SCENE_OVERVIEW:','LOCATION_SEQUENCE:','MAIN_ENTITIES:','KEY_OBJECTS:','EVENT_FLOW','STATE_CHANGES:','PROMINENT_TEXT:','ANCHOR_MOMENTS','TAGS'];repairs=[]
   for penalty in [1.0,1.05]:
    response=caption_request(client,dict(model='qwen3-vl-8b',messages=[{'role':'user','content':content}],max_tokens=2048,temperature=.7,top_p=.8,seed=42,extra_body={'top_k':20,'repetition_penalty':penalty}),'event');choice=response.choices[0];text=choice.message.content or '';missing=[x for x in required if x not in text]
    if not all(x in text for x in ['BEGIN','MIDDLE','END']):missing.append('BEGIN/MIDDLE/END')
    attempt={'max_tokens':2048,'repetition_penalty':penalty,'finish_reason':choice.finish_reason,'usage':response.usage.model_dump(mode='json') if response.usage else None,'retry_kind':'missing_required_sections','missing_sections':missing}
    repairs.append(attempt);write_json(diagnostics/f'event_0021_structure_repair_{len(repairs)}.json',{'attempt':attempt,'raw_output':text,'effective_prompt':prompt})
    print('STRUCTURE_REPAIR',penalty,choice.finish_reason,missing,flush=True)
    if not missing and choice.finish_reason!='length':break
   else:raise ValueError('Required sections still missing after bounded repair')
   record={**original,'caption':text,'api_seconds':original['api_seconds']+time.perf_counter()-started,'attempts':original['attempts']+repairs,'structure_repair':{'original_record':str(backup),'effective_prompt':prompt,'prompt_sha256':hashlib.sha256(prompt.encode()).hexdigest(),'reason':'Missing ANCHOR_MOMENTS section','frames_reused':len(frames)}}
   write_json(path,record)
 finally:monitor.close()
 # Preserve failed-attempt timing and logs before resuming existing valid cache.
 archive=out/'offline_attempt_01';archive.mkdir(exist_ok=True)
 for name in ['offline.log','offline_monitor','offline_status.json']:
  f=out/name
  if f.exists():f.rename(archive/name)
 for name in ['qa.log','qa_status.json','qa_job.json']:
  f=out/name
  if f.exists():
   if name=='qa_job.json':
    previous=json.loads(f.read_text());cmd=Path('/proc')/str(previous['pid'])/'cmdline'
    if cmd.exists() and b'cfd_videomme_single.py' in cmd.read_bytes():raise RuntimeError('Previous QA process still active; keep it running instead of archiving')
   f.rename(archive/name)
 env=dict(os.environ);env['HF_HUB_OFFLINE']='1';env['TRANSFORMERS_OFFLINE']='1'
 with (out/'offline.log').open('w') as log:proc=subprocess.Popen([str(runtime_python()),'-u',str(project_join(ROOT, 'cfd_videomme_single.py')),'offline','--run-dir',str(out)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
 job.update(pid=proc.pid,offline_attempt=2,structure_repair_event_id=21);write_json(project_join(ROOT, 'outputs/videomme/latest_single_job.json'),job);print('RESUMED',proc.pid,flush=True)
if __name__=='__main__':main()
