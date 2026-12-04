"""Isolated offline caption fallback comparison; API key stays in child environment."""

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

import os,json,time,subprocess,sys,hashlib,shutil,re
from pathlib import Path
from collections import Counter
from types import SimpleNamespace
ROOT=Path(str(project_root()))
POINTER=project_join(ROOT, 'outputs/videomme/latest_fallback_ab_job.json')
def looping(text):
    sentences=[re.sub(r'\s+',' ',s.strip()).lower() for s in re.split(r'(?<=[.!?])\s+|\n+',text) if s.strip()]
    # Only inspect a recent suffix; repeated real actions remain a possible false positive.
    tail=sentences[-24:]
    return len(tail)>=12 and max(Counter(tail).values())>=6 and (len(tail)-len(set(tail)))/len(tail)>=.5

def worker(experiment):
    out=Path(experiment);baseline=out/'baseline'
    from openai import OpenAI
    key=os.environ['DEEPSEEK_API_KEY']
    write=lambda f,v: f.write_text(json.dumps(v,ensure_ascii=False,indent=2))
    statefile=out/'hybrid_wait_status.json'
    deadline=time.monotonic()+14400
    while True:
        f=baseline/'offline_status.json';s=json.loads(f.read_text()) if f.exists() else {}
        if s.get('state')=='error':
            write(statefile,{'state':'blocked_baseline_failed','baseline_error':s});return
        if s.get('state')=='complete' and (baseline/'offline_monitor/performance_summary.json').exists():break
        if time.monotonic()>deadline:raise TimeoutError('Baseline did not finish within 4 hours')
        write(statefile,{'state':'waiting_for_baseline'});time.sleep(3)
    hybrid=out/'hybrid';hybrid.mkdir()
    old=baseline/'offline_project';iso=hybrid/'offline_project';iso.mkdir()
    for n in ['models','tools','cfd_split_pipeline.py']:(iso/n).symlink_to(project_join(ROOT, n),target_is_directory=(project_join(ROOT, n)).is_dir())
    for n in ['cfd_offline_pipeline.py','cfd_caption_clips.py','cfd_caption_events.py','cfd_videomme_single.py']:shutil.copy2(old/n,iso/n)
    caption_module=iso/'cfd_caption_clips.py'
    caption_text=caption_module.read_text().replace('"caption_source":"local_8b",','"caption_source":getattr(response,"caption_source","local_8b"),')
    caption_text=caption_text.replace('"finish_reason":response.choices[0].finish_reason,','"finish_reason":response.choices[0].finish_reason,"source":getattr(response,"caption_source","local_8b"),')
    caption_module.write_text(caption_text)
    shutil.copytree(old/'prompt',iso/'prompt')
    cfg=json.loads((baseline/'selection.json').read_text());vid=cfg['videoID'];cache=iso/'cache'/vid;cache.mkdir(parents=True)
    shutil.copytree(old/'cache'/vid/'segmentation',cache/'segmentation');shutil.copy2(old/'cache'/vid/'caption_sampling_config.json',cache/'caption_sampling_config.json')
    cfg.update(offline_project_root=str(iso),online_fallback=True,fallback_model='deepseek-flash',local_retry=False,repetition_detector={'window_sentences':24,'minimum_sentences':12,'minimum_sentence_frequency':6,'minimum_duplicate_fraction':.5},comparison_note='Hybrid detects exact repetitive sentences during streaming; baseline uses existing full-length completion and local retries. Savings combine early abort and remote fallback.')
    write(hybrid/'selection.json',cfg);shutil.copy2(baseline/'questions.json',hybrid/'questions.json')
    sys.path.insert(0,str(iso));sys.path.append(str(ROOT))
    import cfd_caption_clips as cc
    import cfd_videomme_single as runner
    cloud=OpenAI(base_url='https://api.deepseek.com',api_key=key,timeout=600,max_retries=0,default_headers={'Accept-Encoding':'identity'})
    ledger=[]
    def request(local,kwargs,kind):
        local_started=time.perf_counter();text='';usage=None;finish=None;trigger=None
        chunks=local.chat.completions.create(**kwargs,stream=True,stream_options={'include_usage':True})
        try:
            for chunk in chunks:
                if getattr(chunk,'usage',None):usage=chunk.usage
                for choice in chunk.choices:
                    text+=getattr(choice.delta,'content',None) or ''
                    if choice.finish_reason:finish=choice.finish_reason
                if looping(text):trigger='repetition';break
                if kind=='event':
                    bounded=cc.bound_event_tags(text)
                    if bounded is not None:text=bounded;finish='tags_limit';break
        finally:chunks.close()
        if trigger is None and finish=='length':trigger='token_limit'
        if trigger is None and finish not in {'stop','tags_limit'}:raise RuntimeError('Incomplete local stream')
        row={'kind':kind,'frame_count':sum(c.get('type')=='image_url' for c in kwargs['messages'][0]['content']),'local_seconds':time.perf_counter()-local_started,'trigger':trigger,'local_finish_reason':finish,'local_usage':usage.model_dump(mode='json') if usage else None,'local_output':text,'timestamps':[c['text'] for c in kwargs['messages'][0]['content'] if c.get('type')=='text' and c.get('text','').startswith('Video timestamp:')]}
        if trigger:
            begin=time.perf_counter()
            try:
                from cfd_cloud_caption_guard import generate_guarded
                diagnostic=hybrid/'cloud_diagnostics'/('request_'+str(len(ledger)+1)+'_'+str(time.time_ns()))
                def audit_cloud(attempts):
                    row['cloud_attempts']=attempts
                    row['cloud_seconds']=sum(a['seconds'] for a in attempts)
                    row['cloud_usage_complete']=all(a['usage_complete'] for a in attempts)
                    if not any(r is row for r in ledger):ledger.append(row)
                    write(hybrid/'fallback_requests.json',ledger)
                response=generate_guarded(cloud,kwargs['messages'],kind,diagnostic,audit=audit_cloud)
                row.update(cloud_seconds=time.perf_counter()-begin,cloud_finish_reason='stop',
                    cloud_usage=response.usage.model_dump(mode='json') if response.usage else None,
                    cloud_output=response.choices[0].message.content,caption_source='deepseek-flash')
                write(hybrid/'fallback_requests.json',ledger)
                return response
            except Exception as exc:
                row['cloud_error']=str(exc)
                if not ledger or ledger[-1] is not row:ledger.append(row)
                write(hybrid/'fallback_requests.json',ledger);raise
        row['caption_source']='local_8b';ledger.append(row);write(hybrid/'fallback_requests.json',ledger)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text),finish_reason=finish)],usage=usage)
    cc.caption_request=request
    try:
        write(statefile,{'state':'running','hybrid_dir':str(hybrid)});runner.offline(hybrid)
        write(statefile,{'state':'complete','hybrid_dir':str(hybrid)})
    except Exception as exc:
        write(statefile,{'state':'error','error':str(exc),'hybrid_dir':str(hybrid)});raise
    finally:
        calls=[a for r in ledger for a in r.get('cloud_attempts',[])]
        totals={'requests':len(calls),'known_prompt_tokens':0,'known_completion_tokens':0,'known_total_tokens':0,
                'usage_missing_requests':sum(not a['usage_complete'] for a in calls),
                'usage_complete':all(a['usage_complete'] for a in calls)}
        for a in calls:
            for k in ['prompt_tokens','completion_tokens','total_tokens']:
                totals['known_'+k]+=(a.get('usage') or {}).get(k,0)
        write(hybrid/'cloud_token_summary.json',totals)

def launch(key):
    if not isinstance(key,str) or not key.strip():raise ValueError('Missing private API key')
    job=json.loads(POINTER.read_text());out=Path(job['experiment_dir'])
    if (out/'hybrid_job.json').exists():raise RuntimeError('A hybrid worker was already launched; inspect status before starting another')
    env=dict(os.environ);env['DEEPSEEK_API_KEY']=key
    with (out/'hybrid_worker.log').open('a') as log:
        proc=subprocess.Popen([str(runtime_python()),'-u',str(Path(__file__).resolve()),'worker',str(out)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
    result={'pid':proc.pid,'experiment_dir':str(out),'key_saved_to_disk':False};(out/'hybrid_job.json').write_text(json.dumps(result,indent=2));print('Hybrid worker queued after baseline. PID:',proc.pid);return result
if __name__=='__main__':worker(sys.argv[2])
