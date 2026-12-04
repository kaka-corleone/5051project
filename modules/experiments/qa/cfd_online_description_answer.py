"""Online answer from independent local descriptions only; not direct online image reasoning."""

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

import json,time,os
from pathlib import Path
from openai import OpenAI
from cfd_long_video_test import ROOT,QUESTIONS,ANSWERS
from cfd_pipeline import normalize_template,fill_template,validate_answer
from cfd_time_normalization import normalize_question_times
from cfd_json_output import JSONConstrainedClient
from cfd_caption_clips import write_json

def run(client,output):
 output=Path(output);output.mkdir(parents=True,exist_ok=True)
 if (output/'progress.json').exists():raise ValueError('Use a fresh output directory')
 start=time.perf_counter();write_json(output/'progress.json',{'state':'running'})
 question=next(q for q in json.loads(QUESTIONS.read_text()) if q['id']=='Q15')
 pointer=json.loads((project_join(ROOT, 'outputs/throne_30min_test/latest_timestamp_descriptions.json')).read_text())
 source=Path(pointer['output_dir'])/'descriptions.json';descriptions=json.loads(source.read_text())
 rows=descriptions['rows'];blocks=[]
 for row in rows:
  a,b=min(row['frame_timestamps']),max(row['frame_timestamps'])
  blocks.append(f'[{a:.6f}, {b:.6f}] seconds\n'+json.dumps(row['description'],ensure_ascii=False))
 text,notes=normalize_question_times(question['question'])
 text+='\nOptions:\n'+'\n'.join(k+'. '+v for k,v in question['options'].items())
 template=normalize_template((project_join(ROOT, 'prompt/answer_prompt_original.txt')).read_text())
 prompt=fill_template(template,{'{Current Memory List (Time Period + Content Description)}':'\n\n'.join(blocks),'{Question and Options}':text})
 write_json(output/'request_inputs.json',{'question':question,'time_conversions':notes,'description_source':str(source),'memory_scope':'Three independently generated timestamp descriptions only','prompt':prompt,'old_memory_included':False,'previous_answer_included':False,'images_sent':0})
 wrapped=JSONConstrainedClient(client,retries=1)
 api_start=time.perf_counter()
 response=wrapped.chat.completions.create(model='deepseek-flash',messages=[{'role':'user','content':prompt}],max_tokens=4096,extra_body={'thinking':{'type':'disabled'}})
 raw=response.choices[0].message.content
 answer=validate_answer(json.loads(raw),question['options'],1800.131666)
 record={'id':'Q15','model':response.model,'answer':answer,'raw_output':raw,'api_seconds':time.perf_counter()-api_start,'elapsed_seconds':time.perf_counter()-start,'images_sent':0,'scope':'DeepSeek text reasoning over three independent local-8B descriptions; not an online multimodal model viewing original frames. New input condition, not a full-suite replacement.'}
 write_json(output/'prediction.json',record)
 reference=json.loads(ANSWERS.read_text())['Q15']['answer']
 record.update(reference_answer=reference,correct=answer['Answer']==reference)
 write_json(output/'evaluation.json',record);write_json(output/'json_format_attempts.json',wrapped.format_attempts)
 write_json(output/'progress.json',{'state':'complete','elapsed_seconds':record['elapsed_seconds']})
 print('ONLINE_DESCRIPTION_ANSWER',json.dumps(record,ensure_ascii=False),flush=True)
 return record
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args()
 key=os.environ.get('DEEPSEEK_API_KEY')
 if not key:raise SystemExit('Use private notebook key launcher')
 run(OpenAI(base_url='https://api.deepseek.com',api_key=key,timeout=600,default_headers={'Accept-Encoding':'identity'}),a.output)
