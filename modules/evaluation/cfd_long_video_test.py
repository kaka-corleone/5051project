"""Long-video CFD diagnostic suite. References are read only after predictions are saved."""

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

import argparse,hashlib,json,time,os
from pathlib import Path
from dataclasses import asdict
from types import SimpleNamespace
from cfd_pipeline import CFDPipeline,Config
from cfd_caption_clips import write_json
ROOT=Path(str(project_root()))
VIDEO=project_join(ROOT, 'movie/samples/throne_of_blood_30min.mp4')
CACHE=project_join(ROOT, 'cache/throne_of_blood_30min/experiments/04c88823da30')
QUESTIONS=project_join(ROOT, 'test_questions/throne_30min_questions.json')
ANSWERS=project_join(ROOT, 'test_questions/throne_30min_answers.json')

class RoutedClient:
    """Text calls use the chosen reasoning service; image calls stay on local 8B."""
    def __init__(self,text_client,text_model,vision_client,vision_model='qwen3-vl-8b'):
        self.text_client,self.text_model=text_client,text_model
        self.vision_client,self.vision_model=vision_client,vision_model
        self.chat=SimpleNamespace(completions=SimpleNamespace(create=self.create))
    def create(self,**kwargs):
        images=any(isinstance(m.get('content'),list) and any(x.get('type')=='image_url' for x in m['content']) for m in kwargs['messages'])
        client=self.vision_client if images else self.text_client
        kwargs['model']=self.vision_model if images else self.text_model
        if images:
            extra=dict(kwargs.get('extra_body') or {});extra.pop('thinking',None)
            if extra:kwargs['extra_body']=extra
            else:kwargs.pop('extra_body',None)
        return client.chat.completions.create(**kwargs)

def score(predictions,references):
    rows=[]
    for qid,record in predictions.items():
        truth=references[qid];answer=record.get('answer') or {}
        rows.append({'id':qid,'category':truth['category'],'model_answer':answer.get('Answer'),
            'reference_answer':truth['answer'],'correct':not record.get('error') and answer.get('Answer')==truth['answer'],
            'confident':answer.get('Confidence') is True,'termination':record.get('termination'),
            'error':record.get('error'),'seconds':record['elapsed_seconds'],
            'frames_extracted':record['frames_extracted'],'frames_submitted':record['frames_submitted'],
            'api_calls':sum('raw_output' in t for t in record['trace'])})
    n=len(rows);confident=[x for x in rows if x['confident'] and not x['error']]
    categories={c:{'tested':sum(x['category']==c for x in rows),'correct':sum(x['category']==c and x['correct'] for x in rows)} for c in sorted({x['category'] for x in rows})}
    return {'summary':{'tested':n,'correct':sum(x['correct'] for x in rows),'accuracy':sum(x['correct'] for x in rows)/n if n else None,
       'errors':sum(bool(x['error']) for x in rows),'confident_answer_accuracy':sum(x['correct'] for x in confident)/len(confident) if confident else None,
       'confident_coverage':len(confident)/n if n else None,'query_seconds':sum(x['seconds'] for x in rows),
       'api_calls':sum(x['api_calls'] for x in rows),'frames_extracted':sum(x['frames_extracted'] for x in rows),
       'frames_submitted':sum(x['frames_submitted'] for x in rows),'by_category':categories},'rows':rows}

def run_suite(client,model,output_dir,question_ids=None,config=None,mode='local_8b',questions_path=QUESTIONS,answers_path=ANSWERS):
    output=Path(output_dir);output.mkdir(parents=True,exist_ok=True)
    config=config or Config(max_frame_side=896,disable_thinking=mode!='local_8b')
    # Explicit whitelist ensures metadata and references cannot enter a model request.
    questions=[{k:x[k] for k in ('id','question','options')} for x in json.loads(Path(questions_path).read_text())]
    if len({x['id'] for x in questions})!=len(questions):raise ValueError('Duplicate question IDs')
    if question_ids is not None:
        if set(question_ids)-{q['id'] for q in questions}:raise ValueError('Unknown question ID')
        questions=[q for q in questions if q['id'] in question_ids]
    pipeline=CFDPipeline(client,model,VIDEO,CACHE,project_join(ROOT, 'prompt'),output/'queries',config=config)
    signature={'output_contract':getattr(client,'contract_name','legacy_text'), 'pipeline_code_sha256':hashlib.sha256((project_join(ROOT, 'cfd_pipeline.py')).read_bytes()).hexdigest(),'mode':mode,'model':model,'config':asdict(config),'questions':questions,'memories':pipeline.events+pipeline.clips,
       'prompts':[pipeline.answer_template,pipeline.localization_template,pipeline.router_template]}
    fingerprint=hashlib.sha256(json.dumps(signature,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    header=output/'run_config.json'
    if header.exists() and json.loads(header.read_text())['fingerprint']!=fingerprint:raise ValueError('Output directory belongs to another run configuration')
    write_json(header,{'fingerprint':fingerprint,'mode':mode,'reasoning_model':model,'config':asdict(config),
       'visual_model':'qwen3-vl-8b','output_contract':getattr(client,'contract_name','legacy_text'),'references_sent_to_model':False,'external_subtitles_sent_to_model':False,
       'paper_variations':['self-authored 20-question diagnostic','120-second engineering event cap','Qwen sampling profile v1','vision resize up to 896 pixels', 'all-local 8B reasoning' if mode=='local_8b' else 'DeepSeek text reasoning plus local 8B visual answers']})
    predictions={};started=time.perf_counter()
    for i,q in enumerate(questions,1):
        path=output/f'{q["id"]}.json'
        if path.exists():
            saved=json.loads(path.read_text())
            if saved['fingerprint']!=fingerprint:raise ValueError('Stale per-question result')
            predictions[q['id']]=saved['record'];print('REUSE',q['id'],flush=True);continue
        print(f'QUESTION {i}/{len(questions)} {q["id"]}',flush=True)
        try:record=pipeline.run(q['question'],q['options'])
        except Exception:
            record=pipeline.last_record
        write_json(path,{'fingerprint':fingerprint,'record':record})
        predictions[q['id']]=record
        write_json(output/'progress.json',{'state':'running','completed':len(predictions),'total':len(questions),'elapsed_seconds':time.perf_counter()-started})
    # Read the separate reference file only after all selected predictions have been saved.
    if hasattr(client,'format_attempts'):
        write_json(output/'json_format_attempts.json',client.format_attempts)
    references=json.loads(Path(answers_path).read_text())
    evaluation=score(predictions,references);evaluation['run_config']=str(header)
    evaluation['current_invocation_seconds']=time.perf_counter()-started
    write_json(output/'evaluation.json',evaluation)
    write_json(output/'progress.json',{'state':'complete','completed':len(predictions),'total':len(questions),'elapsed_seconds':evaluation['current_invocation_seconds']})
    print('EVALUATION',json.dumps(evaluation['summary'],ensure_ascii=False),flush=True)
    return evaluation

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',default=None);p.add_argument('--ids',nargs='*')
    p.add_argument('--mode',choices=['local_8b','deepseek_text_local_vision'],default='local_8b')
    p.add_argument('--model',default=None);p.add_argument('--json-output',action='store_true');p.add_argument('--normalize-times',action='store_true');a=p.parse_args()
    from openai import OpenAI
    local=OpenAI(base_url='http://127.0.0.1:8000/v1',api_key='EMPTY',timeout=600,default_headers={'Accept-Encoding':'identity'})
    if a.mode=='local_8b':
        model=a.model or 'qwen3-vl-8b';client=local;name='local_8b_v2'
    else:
        key=os.environ.get('DEEPSEEK_API_KEY')
        if not key:raise SystemExit('DeepSeek API key missing. Run start_throne_deepseek.py and enter it at the hidden prompt.')
        model=a.model or 'deepseek-flash'
        text=OpenAI(base_url='https://api.deepseek.com',api_key=key,timeout=600,default_headers={'Accept-Encoding':'identity'})
        client=RoutedClient(text,model,local);name='deepseek_text_local_vision_v2'
    if a.json_output:
        from cfd_json_output import JSONConstrainedClient
        client=JSONConstrainedClient(client,retries=1)
        name += '_json_v1'
    if a.normalize_times:name += '_time_notes_v1'
    output=a.output or str(project_join(ROOT, 'outputs/throne_30min_test')/name)
    run_suite(client,model,output,question_ids=a.ids,mode=a.mode,config=Config(max_frame_side=896,disable_thinking=a.mode!='local_8b',normalize_question_times=a.normalize_times))
