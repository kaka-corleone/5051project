"""Full offline CFD indexing with KTV frame selection; no cloud calls or QA."""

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

import sys,json,time,hashlib,subprocess,math,ast,io,base64,gc
from pathlib import Path
ROOT=Path(str(project_root()))
sys.path[:0]=[str(project_join(ROOT, 'tools/ktv_deps')),str(ROOT)]
import numpy as np
from PIL import Image
from sklearn.cluster import KMeans
from threadpoolctl import threadpool_limits
from openai import OpenAI,InternalServerError,APIConnectionError,APITimeoutError
from cfd_caption_clips import write_json,caption_request
from cfd_run_monitor import RunMonitor
from cfd_split_pipeline import validate_partition
POLICY=[(2048,1.0),(2048,1.05),(4096,1.1),(2048,1.2),(2048,1.3)]
REQUIRED=['SCENE_OVERVIEW:','LOCATION_SEQUENCE:','MAIN_ENTITIES:','KEY_OBJECTS:','EVENT_FLOW','STATE_CHANGES:','PROMINENT_TEXT:','ANCHOR_MOMENTS','TAGS']
def load_selector(source):
 nodes=[n for n in ast.parse(source.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='video_frame_clustering']
 if len(nodes)!=1:raise ValueError('Missing official KTV selector')
 ns={'np':np,'KMeans':KMeans};exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),'exec'),ns);return ns['video_frame_clustering']
def select_window(timestamps,features,start,end,budget,selector):
 ids=np.flatnonzero((timestamps>=start)&(timestamps<end))
 if not len(ids):raise ValueError('No candidate frame in interval')
 k=min(len(ids),budget)
 if k==len(ids):return ids.tolist()
 # Avoid requesting more clusters than distinct feature vectors.
 k=min(k,len(np.unique(features[ids],axis=0)))
 with threadpool_limits(limits=1):selected=sorted(set(int(i) for i in selector(features[ids],k)))
 if len(selected)!=k:raise ValueError('Official KTV selector returned duplicate representative indices')
 return [int(ids[i]) for i in selected]
def invalid_caption(text,finish,kind):
 if finish=='length':return 'token_limit'
 if finish not in {'stop','tags_limit'}:return 'incomplete_response'
 if not text or not text.strip():return 'empty_caption'
 if kind=='event' and any(key not in text for key in REQUIRED):return 'missing_event_sections'
 return None

def run(out,resume=False):
 import torch,av
 from transformers import Dinov2Model
 from torchvision import transforms
 from cfd_offline_pipeline import ensure_service
 cfg=json.loads((out/'config.json').read_text());video=Path(cfg['video']);iso=out/'offline_project';cache=iso/'cache'/video.stem;index=cache/'ktv_index';index.mkdir(parents=True,exist_ok=True)
 if (out/'status.json').exists() and not resume:raise RuntimeError('Existing run: use --resume to preserve caches')
 if resume and json.loads((out/'status.json').read_text()).get('state')=='complete':raise RuntimeError('Run already complete')
 monitor_dir=out/('monitor_resume_'+str(time.time_ns()) if resume else 'monitor')
 monitor=RunMonitor(monitor_dir,1).start();started=time.perf_counter();all_attempts=json.loads((out/'all_caption_attempts.json').read_text()) if resume else [];counts={};selections={};state={'state':'running'}
 def status(stage,**kw):write_json(out/'status.json',dict(state='running',stage=stage,elapsed_seconds=time.perf_counter()-started,**kw))
 try:
  asr_result=None
  if cfg.get('asr_enabled',False):
   from cfd_asr import ensure_asr_cache
   status('asr_memory')
   with monitor.span('asr_memory'):
    asr_result=ensure_asr_cache(video,out/'asr',cfg.get('asr_model_path'))
  if not resume:
   status('segmentation')
   with monitor.span('segmentation'):
    subprocess.run([str(transnet_python()),str(project_join(ROOT, 'cfd_split_pipeline.py')),str(video),'--project-root',str(iso),'--clip-seconds','30','--max-event-seconds','120'],check=True)
    manifest=json.loads((cache/'segmentation/manifest.json').read_text());duration=manifest['duration_seconds']
    intervals={k:json.loads((cache/'segmentation'/f).read_text()) for k,f in [('clip','clip_intervals.json'),('event','events.json')]}
    for records in intervals.values():validate_partition(records,duration)
   status('local_service')
   with monitor.span('local_service_check'):ensure_service(ROOT,autostart=True)
   candidates=cache/'ktv_candidates';candidates.mkdir(exist_ok=True)
   # Lossless thumbnails retain the same pixels used for feature extraction and caption JPEG encoding.
   status('candidate_frame_extraction')
   with monitor.span('candidate_frame_extraction'):
    timestamps=[];next_time=0.;origin=float(manifest['video_metadata']['timestamp_origin'])
    with av.open(str(video)) as container:
     stream=container.streams.video[0];stream.thread_type='AUTO'
     for frame in container.decode(video=0):
      if frame.time is None:continue
      t=float(frame.time)-origin
      if t<next_time or t>=duration:continue
      img=frame.to_image().convert('RGB');img.thumbnail((448,448));img.save(candidates/f'{len(timestamps):06d}.png',compress_level=1);timestamps.append(t);next_time=math.floor(t)+1
    timestamps=np.asarray(timestamps);assert len(timestamps)>0 and np.all(np.diff(timestamps)>0);np.save(cache/'ktv_timestamps.npy',timestamps)
   status('dino_model_loading')
   with monitor.span('dino_model_loading'):
    torch.set_num_threads(8);model=Dinov2Model.from_pretrained(project_join(ROOT, 'models/dinov2-large'),local_files_only=True).eval();free,_=torch.cuda.mem_get_info();device='cuda' if free>=3*1024**3 else 'cpu';model.to(device)
    transform=transforms.Compose([transforms.Resize(256,interpolation=transforms.InterpolationMode.BICUBIC),transforms.CenterCrop(224),transforms.ToTensor(),transforms.Normalize(mean=[.485,.456,.406],std=[.229,.224,.225])])
    write_json(out/'dino_runtime.json',{'device':device,'dtype':str(next(model.parameters()).dtype),'batch_size':1,'initial_free_gpu_bytes':free})
   status('dino_features',total=len(timestamps))
   with monitor.span('dino_feature_extraction'):
    vectors=[]
    with torch.inference_mode():
     for i in range(len(timestamps)):
      with Image.open(candidates/f'{i:06d}.png') as img:batch=transform(img.convert('RGB')).unsqueeze(0).to(device)
      vectors.append(model(pixel_values=batch).pooler_output.cpu().numpy()[0])
      if (i+1)%100==0:status('dino_features',completed=i+1,total=len(timestamps))
    features=np.asarray(vectors);assert features.shape==(len(timestamps),1024) and np.isfinite(features).all();np.save(cache/'ktv_features.npy',features)
   del model,batch;gc.collect();torch.cuda.empty_cache()
   selector=load_selector(out/'official_source/cluster_keyframe_and_order.py');status('ktv_selection')
   with monitor.span('ktv_clustering'):
    for kind,records in intervals.items():
     for record in records:
      rid=record[kind+'_id'];budget=8 if kind=='clip' else 8*math.ceil(record['duration_seconds']/30)
      ids=select_window(timestamps,features,record['start_seconds'],record['end_seconds'],budget,selector)
      selections[(kind,rid)]=ids
      folder=index/(kind+'s_original_prompt');folder.mkdir(exist_ok=True)
      write_json(folder/(f'_selection_{rid:04d}.json'),{**record,'candidate_count':int(np.sum((timestamps>=record['start_seconds'])&(timestamps<record['end_seconds']))),'budget':budget,'selected_global_indices':ids,'selected_timestamps':timestamps[ids].tolist()})
  else:
   status('resume_cache_validation')
   with monitor.span('resume_cache_validation'):
    manifest=json.loads((cache/'segmentation/manifest.json').read_text());duration=manifest['duration_seconds']
    intervals={k:json.loads((cache/'segmentation'/f).read_text()) for k,f in [('clip','clip_intervals.json'),('event','events.json')]}
    timestamps=np.load(cache/'ktv_timestamps.npy');candidates=cache/'ktv_candidates'
    for kind,records in intervals.items():
     validate_partition(records,duration)
     for record in records:
      rid=record[kind+'_id'];saved=json.loads((index/(kind+'s_original_prompt')/f'_selection_{rid:04d}.json').read_text());ids=saved['selected_global_indices']
      if saved['start_seconds']!=record['start_seconds'] or saved['end_seconds']!=record['end_seconds']:raise ValueError('Selection interval mismatch')
      if not np.array_equal(timestamps[ids],saved['selected_timestamps']):raise ValueError('Selection timestamps mismatch')
      if not all((candidates/f'{i:06d}.png').is_file() for i in ids):raise FileNotFoundError('Missing candidate frame')
      selections[(kind,rid)]=ids
   with monitor.span('local_service_check'):ensure_service(ROOT,autostart=True)
  client=OpenAI(base_url='http://127.0.0.1:8000/v1',api_key='EMPTY',timeout=600,max_retries=0,default_headers={'Accept-Encoding':'identity'})
  fingerprint=hashlib.sha256(json.dumps(cfg,sort_keys=True).encode()).hexdigest()
  for kind in ['clip','event']:
   prompt=(iso/'prompt'/f'{kind}_prompt_original.txt').read_text().strip();combined=[];status(kind+'_memory',completed=0,total=len(intervals[kind]))
   with monitor.span(kind+'_memory_generation'):
    for record in intervals[kind]:
     rid=record[kind+'_id'];monitor.question_id=kind+'_'+str(rid);ids=selections[(kind,rid)]
     folder=index/(kind+'s_original_prompt');record_file=folder/(f'clip_{round(record["start_seconds"]):06d}.json' if kind=='clip' else f'event_{rid:04d}.json')
     if record_file.exists():
      saved=json.loads(record_file.read_text())
      if saved['config_fingerprint']!=fingerprint or saved['frame_timestamps']!=timestamps[ids].tolist() or saved['prompt']!=prompt:raise ValueError('Existing memory configuration mismatch')
      if invalid_caption(saved['caption'],saved['attempts'][-1]['finish_reason'],kind):raise ValueError('Existing memory fails validation')
      combined.append(saved);continue
     content=[{'type':'text','text':prompt}]
     for i in ids:
      with Image.open(candidates/f'{i:06d}.png') as img:
       b=io.BytesIO();img.save(b,format='JPEG');encoded=base64.b64encode(b.getvalue()).decode('ascii')
      content.extend([{'type':'text','text':f'Video timestamp: {timestamps[i]:.2f} seconds'},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+encoded}}])
     folder=index/(kind+'s_original_prompt');attempts=[];api_started=time.perf_counter()
     print('CAPTION',kind,rid,'frames',len(ids),flush=True)
     for number,(budget,repetition) in enumerate(POLICY):
      begin=time.perf_counter()
      for transport_attempt in range(2):
       try:
        response=caption_request(client,dict(model='qwen3-vl-8b',messages=[{'role':'user','content':content}],max_tokens=budget,temperature=.7,top_p=.8,seed=42,presence_penalty=1.5,extra_body={'top_k':20,'repetition_penalty':repetition}),kind)
        break
       except (InternalServerError,APIConnectionError,APITimeoutError) as exc:
        all_attempts.append({'kind':kind,'id':rid,'attempt':number+1,'transport_attempt':transport_attempt+1,'transport_error':type(exc).__name__,'failure':'transport_error','seconds':time.perf_counter()-begin,'usage':None})
        write_json(out/'all_caption_attempts.json',all_attempts)
        if transport_attempt:raise
        print('RETRY_TRANSPORT',kind,rid,type(exc).__name__,flush=True);begin=time.perf_counter()
      choice=response.choices[0];text=choice.message.content or '';failure=invalid_caption(text,choice.finish_reason,kind)
      attempt={'kind':kind,'id':rid,'attempt':number+1,'max_tokens':budget,'repetition_penalty':repetition,'presence_penalty':1.5,'finish_reason':choice.finish_reason,'failure':failure,'seconds':time.perf_counter()-begin,'usage':response.usage.model_dump(mode='json') if response.usage else None}
      attempts.append(attempt);all_attempts.append(attempt);write_json(out/'all_caption_attempts.json',all_attempts)
      if failure is None:break
      diagnostics=folder/'_diagnostics';diagnostics.mkdir(exist_ok=True);write_json(diagnostics/f'{kind}_{rid:04d}_attempt_{number}.json',{'attempt':attempt,'raw_output':text});print('RETRY',kind,rid,failure,flush=True)
     if failure is not None:raise ValueError(f'{kind} {rid}: local retry budget exhausted ({failure})')
     result={**record,'video':str(video),'caption':text,'model':'Qwen3-VL-8B-Instruct','caption_source':'local_8b','frame_timestamps':timestamps[ids].tolist(),'selected_global_indices':ids,'sampling_method':'ktv_dinov2_kmeans','candidate_sampling_fps':1,'thumbnail_max_size':[448,448],'prompt':prompt,'config_fingerprint':fingerprint,'api_seconds':time.perf_counter()-api_started,'attempts':attempts}
     write_json(folder/(f'clip_{round(record["start_seconds"]):06d}.json' if kind=='clip' else f'event_{rid:04d}.json'),result);combined.append(result)
     status(kind+'_memory',completed=len(combined),total=len(intervals[kind]));print('SAVED',kind,rid,round(result['api_seconds'],2),flush=True)
    counts[kind]=len(combined);write_json(index/(kind+'_memory.json'),combined)
   monitor.question_id=None
  status('validate_index')
  with monitor.span('index_validation_and_export'):
   # Load the exact directories consumed by the QA pipeline, but perform no queries.
   from cfd_pipeline import CFDPipeline
   pipeline=CFDPipeline(None,'qwen3-vl-8b',video,index,project_join(ROOT, 'prompt'),out/'queries_not_run')
   assert len(pipeline.events)==counts['event'] and len(pipeline.clips)==counts['clip']
   for k in ['clip','event']:
    values=json.loads((index/(k+'_memory.json')).read_text());validate_partition(values,duration)
    assert all(r['frame_timestamps']==sorted(r['frame_timestamps']) and all(r['start_seconds']<=t<r['end_seconds'] for t in r['frame_timestamps']) for r in values)
   exported={'video':str(video),'cache_dir':str(index),'event_memory':str(index/'event_memory.json'),'clip_memory':str(index/'clip_memory.json'),'event_count':counts['event'],'clip_count':counts['clip'],'segmentation':str(cache/'segmentation'),'sampling_method':'ktv_dinov2_kmeans','online_fallback':False,'qa_executed':False,'elapsed_seconds':time.perf_counter()-started,'config_fingerprint':fingerprint}
   if asr_result is not None:
    exported['asr_transcript']=asr_result['transcript_path']
    exported['asr_audio_present']=asr_result['audio_present']
   write_json(index/'index_manifest.json',exported);write_json(out/'offline_index.json',exported)
  state={'state':'complete','stage':'complete','counts':counts,'index_dir':str(index),'elapsed_seconds':time.perf_counter()-started}
 except Exception as exc:
  state={'state':'error','error_type':type(exc).__name__,'message':str(exc),'elapsed_seconds':time.perf_counter()-started};raise
 finally:
  write_json(out/'status.json',state);perf=monitor.close();totals={k:{'requests':sum(a['kind']==k for a in all_attempts),'retries':sum(a['kind']==k and a['attempt']>1 for a in all_attempts),'failed_attempt_seconds':sum(a['seconds'] for a in all_attempts if a['kind']==k and a['failure'] is not None),'api_seconds':sum(a['seconds'] for a in all_attempts if a['kind']==k)} for k in ['clip','event']}
  write_json(out/'summary.json',{'status':state,'config':cfg,'performance':perf,'requests':totals,'online_requests':0,'online_tokens':0,'qa_executed':False,'resume':resume,'monitor_directory':str(monitor_dir)});print('FINAL',json.dumps(state),flush=True)
if __name__=='__main__':run(Path(sys.argv[1]),resume='--resume' in sys.argv[2:])
