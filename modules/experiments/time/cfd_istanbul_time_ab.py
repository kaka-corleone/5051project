"""Retest historical Istanbul Q04 using the original clip-only index, with/without time notes."""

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

import os,json,time,copy
from pathlib import Path
from openai import OpenAI
from cfd_mcq_test import MCQIndexTester
from cfd_json_output import JSONConstrainedClient
from cfd_time_normalization import normalize_question_times
from cfd_caption_clips import write_json
ROOT=Path(str(project_root()))
def prepare(base):
    question=next(q for q in json.loads((project_join(ROOT, 'test_questions/istanbul_clip_questions.json')).read_text()) if q['id']=='Q04')
    question={k:question[k] for k in ['id','question','options']};result={}
    for arm,enabled in [('control',False),('time_notes',True)]:
        directory=base/arm;directory.mkdir(parents=True,exist_ok=True)
        q=copy.deepcopy(question);conversions=[]
        if enabled:q['question'],conversions=normalize_question_times(q['question'])
        path=directory/'questions.json';write_json(path,[q]);result[arm]={'question':q,'conversions':conversions,'questions_path':path}
    return result

def run(client,base=None):
    base=Path(base or project_join(ROOT, 'outputs/throne_30min_test/istanbul_q04_time_notes_ab_v1'))
    if (base/'comparison.json').exists():raise RuntimeError('This comparison is already complete; use its saved result or a fresh output directory.')
    inputs=prepare(base);results={};start=time.perf_counter()
    for arm,data in inputs.items():
        write_json(base/'progress.json',{'state':'running','arm':arm})
        wrapped=JSONConstrainedClient(client,retries=1)
        tester=MCQIndexTester(wrapped,'deepseek-flash',project_join(ROOT, 'cache/test4(10min)/clip_memory.json'),data['questions_path'],project_join(ROOT, 'prompt/answer_prompt_original.txt'),base/arm)
        bundle=tester.run(['Q04'],continue_on_error=True)
        write_json(base/arm/'json_format_attempts.json',wrapped.format_attempts)
        record=bundle['results'][0]
        results[arm]={'result':record,'memory_count':bundle['memory_count'],'index_sha256':bundle['index_sha256'],'prompt_file_sha256':bundle['prompt_file_sha256'],'conversions':data['conversions'],'output_path':str(tester.last_output)}
    # References are read only after both arms have finished.
    refs=json.loads((project_join(ROOT, 'test_questions/istanbul_clip_answers.json')).read_text())
    ref=next(x for x in refs['answers'] if x['id']=='Q04')
    for data in results.values():
        record=data['result'];answer=record.get('answer') or {}
        data['correct']=record['status']=='ok' and answer.get('Answer')==ref['video_answer']
        periods=answer.get('Time Period')
        data['reference_timestamps_covered']=[t for t in ref['verified_frame_times_seconds'] if isinstance(periods,list) and any(a<=t<=b for a,b in periods)]
    assert results['control']['index_sha256']==results['time_notes']['index_sha256']
    assert results['control']['prompt_file_sha256']==results['time_notes']['prompt_file_sha256']
    report={'state':'complete','question_id':'Q04','video':'Istanbul test4(10min)','scope':'Original clip-only text-index test; matched JSON mode in both arms; only time-conversion notes differ. No pictures, candidate filtering, or routing enforcement.',
        'reference_answer':ref['video_answer'],'reference_evidence_timestamps':ref['verified_frame_times_seconds'],'results':results,'elapsed_seconds':time.perf_counter()-start,
        'caveat':'One question, one request sequence per arm; sampling variability and JSON mode differ from the earliest historical test. No claim of stable improvement.'}
    write_json(base/'comparison.json',report);write_json(base/'progress.json',{'state':'complete','elapsed_seconds':report['elapsed_seconds']})
    print('ISTANBUL_Q04_COMPARISON',json.dumps(report,ensure_ascii=False),flush=True)
    return report
if __name__=='__main__':
    key=os.environ.get('DEEPSEEK_API_KEY')
    if not key:raise SystemExit('Use the hidden-key launcher in notebook 12, or the added cell in notebook 11.')
    run(OpenAI(base_url='https://api.deepseek.com',api_key=key,timeout=600,default_headers={'Accept-Encoding':'identity'}))
