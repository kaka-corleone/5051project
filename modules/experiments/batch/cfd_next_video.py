"""Private-key launcher for the next KTV test. Does not save the key."""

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

import os,json,time,subprocess,sys
from pathlib import Path
ROOT=Path(str(project_root()))
POINTER=project_join(ROOT, 'outputs/videomme/latest_next_video_job.json')
def launch_qa(key):
 if not isinstance(key,str) or not key.strip():raise ValueError('Missing API key')
 job=json.loads(POINTER.read_text());out=Path(job['output_dir']);q=out/'qa'
 if (q/'evaluation.json').exists():raise RuntimeError('QA already complete')
 if (out/'qa_job.json').exists():
  prev=json.loads((out/'qa_job.json').read_text());cmd=Path('/proc')/str(prev['pid'])/'cmdline'
  if cmd.exists() and b'cfd_next_video.py' in cmd.read_bytes():raise RuntimeError('QA already queued')
 env=dict(os.environ);env['DEEPSEEK_API_KEY']=key
 with (q/'worker.log').open('a') as log:
  proc=subprocess.Popen([str(runtime_python()),'-u',str(Path(__file__)),'wait',str(out)],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 result={'pid':proc.pid,'output_dir':str(q),'key_saved_to_disk':False};(out/'qa_job.json').write_text(json.dumps(result,indent=2));print('QA queued:',result);return result
def wait(out):
 deadline=time.monotonic()+14400
 while time.monotonic()<deadline:
  f=out/'status.json';s=json.loads(f.read_text()) if f.exists() else {}
  if s.get('state')=='complete':
   from cfd_memory_qa_compare import worker
   worker(out/'qa');return
  if s.get('state')=='error':
   (out/'qa'/'status.json').write_text(json.dumps({'state':'blocked_on_offline','message':s.get('message')}));raise RuntimeError('Offline failed; key was not written to disk')
  time.sleep(3)
 raise TimeoutError('Offline wait timeout')
if __name__=='__main__':wait(Path(sys.argv[2]))
