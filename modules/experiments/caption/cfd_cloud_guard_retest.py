"""Targeted cloud-guard test for video LqaSTy0swNE, 690-720 seconds."""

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

import json,os,sys,subprocess,time,base64,io,hashlib
from pathlib import Path
ROOT=Path(str(project_root()))
def worker(out):
 from openai import OpenAI
 from cfd_cloud_caption_guard import generate_guarded
 from cfd_penalty_experiment import get_frames
 from cfd_caption_clips import write_json
 from cfd_run_monitor import RunMonitor
 cfg=json.loads((out/'config.json').read_text());record=json.loads(Path(cfg['source_record']).read_text())
 monitor=RunMonitor(out/'monitor',1).start();origin=time.perf_counter();attempts=[]
 try:
  with monitor.span('frame_preparation'):
   frames=get_frames(record);content=[{'type':'text','text':record['prompt']}];digests=[]
   for timestamp,img in frames:
    buffer=io.BytesIO();img.save(buffer,format='JPEG');data=buffer.getvalue();digests.append(hashlib.sha256(data).hexdigest())
    content.extend([{'type':'text','text':f'Video timestamp: {timestamp:.2f} seconds'},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(data).decode('ascii')}}])
   write_json(out/'frames.json',{'timestamps':[t for t,_ in frames],'jpeg_sha256':digests,'prompt':record['prompt']})
  client=OpenAI(base_url='https://api.deepseek.com',api_key=os.environ['DEEPSEEK_API_KEY'],timeout=600,max_retries=0,default_headers={'Accept-Encoding':'identity'})
  def audit(rows):
   attempts[:]=rows;write_json(out/'progress.json',{'state':'running','attempts_completed':len(rows),'last_failure':rows[-1]['failure']})
  with monitor.span('guarded_cloud_caption'):
   result=generate_guarded(client,[{'role':'user','content':content}],'clip',out/'cloud_diagnostics',audit=audit)
  write_json(out/'caption.json',{'caption':result.choices[0].message.content,'caption_source':'deepseek-flash','start_seconds':record['start_seconds'],'end_seconds':record['end_seconds'],'frame_timestamps':record['frame_timestamps'],'test_only':True})
  state={'state':'complete','accepted':True}
 except Exception as exc:state={'state':'error','accepted':False,'error_type':type(exc).__name__,'message':str(exc)}
 finally:
  tokens={k:sum((a.get('usage') or {}).get(k,0) for a in attempts) for k in ['prompt_tokens','completion_tokens','total_tokens']}
  state.update(elapsed_seconds=time.perf_counter()-origin,attempts=len(attempts),known_tokens=tokens,usage_complete=all(a['usage_complete'] for a in attempts),usage_missing_calls=sum(not a['usage_complete'] for a in attempts),token_note='Known usage only. An early-aborted stream may omit usage; missing usage is not zero cost.')
  write_json(out/'result.json',state);write_json(out/'progress.json',state);monitor.close();print(json.dumps(state),flush=True)
def launch(key):
 if not isinstance(key,str) or not key.strip():raise ValueError('Missing API key')
 job=json.loads((project_join(ROOT, 'outputs/videomme/latest_fallback_ab_job.json')).read_text());experiment=Path(job['experiment_dir'])
 files=list((experiment/'baseline/offline_project/cache').rglob('clip_000690.json'));assert len(files)==1
 out=experiment/('cloud_guard_retest_'+str(time.time_ns()));out.mkdir()
 config={'source_record':str(files[0]),'model':'deepseek-flash','maximum_cloud_calls':2,'first_prompt':'original paper prompt','retry_prompt':'original plus explicit non-repetition and ending rule','source_hashes':{n:hashlib.sha256((project_join(ROOT, n)).read_bytes()).hexdigest() for n in ['cfd_cloud_caption_guard.py',Path(__file__).name]}}
 (out/'config.json').write_text(json.dumps(config,indent=2));env=dict(os.environ);env['DEEPSEEK_API_KEY']=key
 with (out/'worker.log').open('w') as log:
  proc=subprocess.Popen([str(runtime_python()),'-u',str(Path(__file__).resolve()),'worker',str(out)],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 result={'pid':proc.pid,'output_dir':str(out),'key_saved_to_disk':False};(project_join(ROOT, 'outputs/videomme/latest_cloud_guard_retest.json')).write_text(json.dumps(result,indent=2));print('Guard retest started:',result);return result
if __name__=='__main__':worker(Path(sys.argv[2]))
