"""KTV frame selection adapted to cached 30-second clips; no token pruning."""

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

import sys,json,time,ast,io,base64,hashlib,gc,statistics
from pathlib import Path
ROOT=Path(str(project_root()))
sys.path[:0]=[str(project_join(ROOT, 'tools/ktv_deps')),str(ROOT)]
import numpy as np
from sklearn.cluster import KMeans
from threadpoolctl import threadpool_limits
from PIL import Image,ImageDraw
from openai import OpenAI
from cfd_caption_clips import write_json
from cfd_penalty_experiment import get_frames,repetition_metrics
from cfd_run_monitor import RunMonitor

def run(out):
 import torch
 from transformers import Dinov2Model
 from torchvision import transforms
 cfg=json.loads((out/'config.json').read_text());monitor=RunMonitor(out/'monitor',1).start();started=time.perf_counter();rows=[];prepared={};selections={}
 def progress(stage,**kw):write_json(out/'progress.json',dict(state='running',stage=stage,**kw))
 try:
  source=out/'official_source/cluster_keyframe_and_order.py';tree=ast.parse(source.read_text());functions=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='video_frame_clustering'];assert len(functions)==1
  namespace={'np':np,'KMeans':KMeans};exec(compile(ast.Module(body=functions,type_ignores=[]),str(source),'exec'),namespace);select=namespace['video_frame_clustering']
  with threadpool_limits(limits=1):sanity=select(np.array([[0.,0.],[.01,0.],[10.,10.],[10.01,10.]]),2)
  assert len(set(sanity))==2 and any(i<2 for i in sanity) and any(i>=2 for i in sanity)
  write_json(out/'selector_sanity.json',{'passed':True,'indices':[int(i) for i in sanity]})
  for key,path in cfg['records'].items():
   monitor.question_id='clip_'+key;progress('frame_preparation',clip=key)
   with monitor.span('frame_preparation'):
    record=json.loads(Path(path).read_text());frames=get_frames(record);encoded=[];digests=[]
    for t,img in frames:
     b=io.BytesIO();img.save(b,format='JPEG');data=b.getvalue();encoded.append(base64.b64encode(data).decode('ascii'));digests.append(hashlib.sha256(data).hexdigest())
    prepared[key]=(record,frames,encoded)
    write_json(out/f'frames_{int(key):06d}.json',{'timestamps':[t for t,_ in frames],'jpeg_sha256':digests,'prompt_sha256':hashlib.sha256(record['prompt'].encode()).hexdigest()})
  progress('dino_model_loading')
  with monitor.span('dino_model_loading'):
   torch.set_num_threads(8);model=Dinov2Model.from_pretrained(project_join(ROOT, 'models/dinov2-large'),local_files_only=True).eval()
   free,_=torch.cuda.mem_get_info();device='cuda' if free>=3*1024**3 else 'cpu';model.to(device)
   transform=transforms.Compose([transforms.Resize(256,interpolation=transforms.InterpolationMode.BICUBIC),transforms.CenterCrop(224),transforms.ToTensor(),transforms.Normalize(mean=[.485,.456,.406],std=[.229,.224,.225])])
   write_json(out/'feature_model_runtime.json',{'device':device,'dtype':str(next(model.parameters()).dtype),'initial_free_gpu_bytes':free})
  for key,(record,frames,encoded) in prepared.items():
   monitor.question_id='clip_'+key;progress('dino_features',clip=key)
   with monitor.span('dino_feature_extraction'):
    vectors=[]
    with torch.inference_mode():
     for _,img in frames:
      batch=transform(img).unsqueeze(0).to(device);vectors.append(model(pixel_values=batch).pooler_output.cpu().numpy()[0])
    features=np.asarray(vectors);assert features.shape==(30,1024) and np.isfinite(features).all();np.save(out/f'features_{int(key):06d}.npy',features)
   with monitor.span('ktv_clustering'):
    with threadpool_limits(limits=1):chosen=sorted(int(i) for i in select(features,cfg['k']))
    assert len(set(chosen))==cfg['k'] and all(0<=i<30 for i in chosen)
    uniform=np.linspace(0,29,cfg['k'],dtype=int).tolist();selections[key]={'uniform30':list(range(30)),'uniform8':uniform,'ktv8':chosen}
    write_json(out/f'selection_{int(key):06d}.json',{'indices':selections[key],'timestamps':{c:[frames[i][0] for i in ids] for c,ids in selections[key].items()},'ktv_max_gap_seconds':float(max(np.diff([frames[i][0] for i in chosen]))),'note':'Official clustering representatives only; no forced endpoints or gap filling.'})
   sheet=Image.new('RGB',(1344,800),'white');draw=ImageDraw.Draw(sheet)
   for i,(ts,img) in enumerate(frames):
    thumb=img.copy();thumb.thumbnail((220,126));x=(i%6)*224;y=(i//6)*160;sheet.paste(thumb,(x+2,y+2));draw.text((x+3,y+131),f'{ts:.2f}s KTV:{i in chosen}',fill='green' if i in chosen else 'black')
    if i in chosen:draw.rectangle((x,y,x+223,y+159),outline='green',width=3)
   sheet.save(out/f'contact_{int(key):06d}.jpg')
  del model,batch;gc.collect();torch.cuda.empty_cache()
  client=OpenAI(base_url='http://127.0.0.1:8000/v1',api_key='EMPTY',timeout=600,max_retries=0,default_headers={'Accept-Encoding':'identity'})
  for number,(key,(record,frames,encoded)) in enumerate(prepared.items()):
   order=cfg['conditions'][number:]+cfg['conditions'][:number]
   for condition in order:
    ids=selections[key][condition];monitor.question_id='clip_'+key;progress('caption_generation',clip=key,condition=condition,completed=len(rows),total=9)
    content=[{'type':'text','text':record['prompt']}]
    for i in ids:content.extend([{'type':'text','text':f'Video timestamp: {frames[i][0]:.2f} seconds'},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+encoded[i]}}])
    begin=time.perf_counter()
    with monitor.span(condition):
     response=client.chat.completions.create(model='qwen3-vl-8b',messages=[{'role':'user','content':content}],max_tokens=2048,temperature=.7,top_p=.8,seed=42,presence_penalty=1.5,extra_body={'top_k':20,'repetition_penalty':1.0})
    choice=response.choices[0];text=choice.message.content or '';row={'clip_start':int(key),'condition':condition,'frame_count':len(ids),'selected_indices':ids,'timestamps':[frames[i][0] for i in ids],'seconds':time.perf_counter()-begin,'finish_reason':choice.finish_reason,'caption':text,'usage':response.usage.model_dump(mode='json') if response.usage else None,'metrics':repetition_metrics(text)}
    rows.append(row);write_json(out/f'clip_{int(key):06d}_{condition}.json',row);print('RESULT',json.dumps({k:v for k,v in row.items() if k not in ['caption','timestamps','selected_indices']}),flush=True)
  summary=[]
  for condition in cfg['conditions']:
   group=[r for r in rows if r['condition']==condition];summary.append({'condition':condition,'count':len(group),'normal_stop':sum(r['finish_reason']=='stop' for r in group),'hit_token_limit':sum(r['finish_reason']=='length' for r in group),'total_api_seconds':sum(r['seconds'] for r in group),'mean_api_seconds':statistics.mean(r['seconds'] for r in group),'mean_output_tokens':statistics.mean(r['usage']['completion_tokens'] for r in group),'mean_exact_duplicate_fraction':statistics.mean(r['metrics']['exact_duplicate_sentence_fraction'] for r in group)})
  write_json(out/'results.json',{'summary':summary,'rows':rows,'semantic_quality_note':'Normal termination does not prove correct or complete descriptions; feature extraction and clustering costs are recorded separately.'})
  write_json(out/'progress.json',{'state':'complete','completed':len(rows),'total':9,'elapsed_seconds':time.perf_counter()-started});print('COMPLETE',json.dumps(summary),flush=True)
 except Exception as exc:
  write_json(out/'progress.json',{'state':'error','error_type':type(exc).__name__,'message':str(exc),'completed':len(rows),'elapsed_seconds':time.perf_counter()-started});raise
 finally:monitor.close()
if __name__=='__main__':run(Path(sys.argv[1]))
