"""Memory-first full 20 questions; DeepSeek handles every online stage including images."""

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

import os,argparse
from openai import OpenAI
from cfd_monitored_retest import run
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--require-clip-read',action='store_true');a=p.parse_args()
 key=os.environ.get('DEEPSEEK_API_KEY')
 if not key:raise SystemExit('Launch from private notebook key entry')
 client=OpenAI(base_url='https://api.deepseek.com',api_key=key,timeout=600,default_headers={'Accept-Encoding':'identity'})
 run(client,a.output,online_visual=True,require_clip_read=a.require_clip_read)
