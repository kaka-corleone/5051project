"""Matched two-arm diagnostic: only program-computed time notes differ. No time-range guard."""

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

import os,json,time
from pathlib import Path
from openai import OpenAI
from cfd_long_video_test import run_suite,RoutedClient
from cfd_json_output import JSONConstrainedClient
from cfd_pipeline import Config
from cfd_caption_clips import write_json
ROOT=Path(str(project_root()))
def run(client,model='deepseek-flash',mode='deepseek_text_local_vision'):
    base=project_join(ROOT, 'outputs/throne_30min_test')/('deepseek_time_notes_ab_v1' if mode!='local_8b' else 'local_time_notes_ab_v1')
    base.mkdir(parents=True,exist_ok=True);start=time.perf_counter();results={}
    for name,enabled in [('control',False),('time_notes',True)]:
        write_json(base/'progress.json',{'state':'running','arm':name,'elapsed_seconds':time.perf_counter()-start})
        wrapped=JSONConstrainedClient(client,retries=1)
        results[name]=run_suite(wrapped,model,base/name,question_ids=['Q11','Q16'],mode=mode,
            config=Config(max_frame_side=896,disable_thinking=mode!='local_8b',normalize_question_times=enabled))
    report={'state':'complete','scope':'Two-question one-run-per-arm diagnostic; model randomness may affect results. Not a full benchmark or a causal performance estimate.',
       'changed_factor':'Append deterministic unit conversions to the question before every reasoning stage. No candidate filtering or forced router decisions.',
       'control':results['control'],'time_notes':results['time_notes'],'elapsed_seconds':time.perf_counter()-start}
    write_json(base/'comparison.json',report);write_json(base/'progress.json',{'state':'complete','elapsed_seconds':report['elapsed_seconds']})
    print('TIME_NOTES_COMPARISON',json.dumps({k:v['summary'] for k,v in results.items()},ensure_ascii=False),flush=True)
if __name__=='__main__':
    key=os.environ.get('DEEPSEEK_API_KEY')
    if not key:raise SystemExit('Missing DeepSeek API key; use notebook 11 hidden input.')
    local=OpenAI(base_url='http://127.0.0.1:8000/v1',api_key='EMPTY',timeout=600,default_headers={'Accept-Encoding':'identity'})
    text=OpenAI(base_url='https://api.deepseek.com',api_key=key,timeout=600,default_headers={'Accept-Encoding':'identity'})
    run(RoutedClient(text,'deepseek-flash',local))
