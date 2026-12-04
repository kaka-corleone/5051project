"""Enter the key privately, then launch the authorized DeepSeek diagnostic in the background."""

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

import argparse,getpass,json,os,subprocess,sys,time
from pathlib import Path
import requests
ROOT=Path(str(project_root()))

def launch(key,model='deepseek-flash',json_output=False,question_ids=None,time_notes_ab=False,istanbul_ab=False,monitored_retest=False,consistency_retry=False,online_descriptions=False,cloud_frame_first=False,memory_first_online=False,force_dual_memory=False):
    if not key.strip():raise ValueError('No API key entered')
    response=requests.get('http://127.0.0.1:8000/v1/models',timeout=5)
    response.raise_for_status()
    if 'qwen3-vl-8b' not in [m['id'] for m in response.json()['data']]:raise RuntimeError('Local visual model is not ready')
    directory=project_join(ROOT, 'outputs/throne_30min_test');directory.mkdir(parents=True,exist_ok=True)
    pointer=directory/'latest_deepseek_job.json'
    if pointer.exists():
        previous=json.loads(pointer.read_text())
        try:
            cmd=Path(f"/proc/{previous['pid']}/cmdline").read_bytes()
            if b'cfd_long_video_test.py' in cmd or b'cfd_time_notes_ab.py' in cmd or b'cfd_istanbul_time_ab.py' in cmd or b'cfd_monitored_retest.py' in cmd or b'cfd_consistency_visual_retry.py' in cmd or b'cfd_online_description_answer.py' in cmd or b'cfd_cloud_frame_first.py' in cmd or b'cfd_memory_first_online.py' in cmd:raise RuntimeError('A DeepSeek test is already running')
        except FileNotFoundError:pass
    log=directory/f'deepseek_{time.time_ns()}.log'
    environment=dict(os.environ);environment['DEEPSEEK_API_KEY']=key
    args=[sys.executable,'-u',str(project_join(ROOT, 'cfd_long_video_test.py')),'--mode','deepseek_text_local_vision','--model',model]
    name='deepseek_text_local_vision_v2'
    if json_output:
        args += ['--json-output'];name += '_json_v1'
    if question_ids:
        if any(not isinstance(q,str) or not q.startswith('Q') or not q[1:].isdigit() for q in question_ids):raise ValueError('Invalid question IDs')
        args += ['--ids']+list(question_ids)
        name += '_'+'_'.join(question_ids)
    output=directory/name
    args += ['--output',str(output)]
    if time_notes_ab:
        args=[sys.executable,'-u',str(project_join(ROOT, 'cfd_time_notes_ab.py'))]
        output=directory/'deepseek_time_notes_ab_v1'
    if istanbul_ab:
        args=[sys.executable,'-u',str(project_join(ROOT, 'cfd_istanbul_time_ab.py'))]
        output=directory/'istanbul_q04_time_notes_ab_v1'
    if monitored_retest:
        output=directory/('throne_full20_json_time_gpu_'+str(time.time_ns()))
        args=[sys.executable,'-u',str(project_join(ROOT, 'cfd_monitored_retest.py')),'--output',str(output)]
    if consistency_retry:
        baseline=Path(json.loads((directory/'latest_full20_summary.json').read_text())['run_dir'])
        if not (baseline/'Q15.json').exists():raise ValueError('Missing frozen full-suite baseline')
        output=directory/('consistency_visual_retry_'+str(time.time_ns()))
        args=[sys.executable,'-u',str(project_join(ROOT, 'cfd_consistency_visual_retry.py')),'--output',str(output),'--baseline',str(baseline)]
    if online_descriptions:
        output=directory/('q15_online_independent_descriptions_'+str(time.time_ns()))
        args=[sys.executable,'-u',str(project_join(ROOT, 'cfd_online_description_answer.py')),'--output',str(output)]
    if cloud_frame_first:
        output=directory/('q15_cloud_frame_first_'+str(time.time_ns()))
        args=[sys.executable,'-u',str(project_join(ROOT, 'cfd_cloud_frame_first.py')),'--output',str(output)]
    if memory_first_online or force_dual_memory:
        output=directory/(('throne_force_dual_memory_tokens_' if force_dual_memory else 'throne_memory_first_online_tokens_')+str(time.time_ns()))
        args=[sys.executable,'-u',str(project_join(ROOT, 'cfd_memory_first_online.py')),'--output',str(output)]
        if force_dual_memory:args += ['--require-clip-read']
    with log.open('w') as handle:
        process=subprocess.Popen(args,cwd=ROOT,env=environment,stdin=subprocess.DEVNULL,stdout=handle,stderr=subprocess.STDOUT,start_new_session=True)
    environment.pop('DEEPSEEK_API_KEY',None)
    job={'pid':process.pid,'log':str(log),'model':model,'mode':'deepseek_text_local_vision','started_at_unix':time.time(),
         'output_dir':str(output),'force_dual_memory':force_dual_memory,'memory_first_online':memory_first_online,'cloud_frame_first':cloud_frame_first,'online_descriptions':online_descriptions,'consistency_retry':consistency_retry,'monitored_retest':monitored_retest,'istanbul_ab':istanbul_ab,'time_notes_ab':time_notes_ab,'json_output':json_output,'question_ids':question_ids,'api_key_saved_to_disk':False}
    pointer.write_text(json.dumps(job,ensure_ascii=False,indent=2))
    print('Started PID:',process.pid,'\nLog:',log,'\nYou can close this terminal. The key was not written to a file.',flush=True)
    return job

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--model',default='deepseek-flash');args=parser.parse_args()
    key=os.environ.get('DEEPSEEK_API_KEY') or getpass.getpass('DeepSeek API Key (hidden): ')
    launch(key,args.model)
