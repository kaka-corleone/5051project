"""Matched presence penalty A/B with original paper prompt and repetition penalty fixed at 1.0."""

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

import argparse,base64,copy,hashlib,io,json,statistics,time
from pathlib import Path
from openai import OpenAI
from cfd_caption_clips import write_json
from cfd_penalty_experiment import STARTS,get_frames,repetition_metrics
from cfd_run_monitor import RunMonitor
ROOT=Path(str(project_root()))
RULE=("\n\nAdditional non-repetition rule: Describe each distinct observable micro-action or state change only once. "
      "When consecutive frames show the same continuing action or unchanged state, describe it once rather than once per frame. "
      "Do not repeat a sentence or restate the same observation using synonyms. "
      "When a new action, state change, or scene appears, continue describing it in chronological order; cover all distinct scenes in the clip. "
      "Preserve visible object attributes, spatial relations, and readable text. Finish after all distinct observable content has been described; do not add repetitions to fill the response.")
def run(out):
 out.mkdir(parents=True,exist_ok=True)
 if (out/'config.json').exists():raise RuntimeError('Use a fresh output directory')
 monitor=RunMonitor(out/'monitor',1).start();rows=[];origin=time.perf_counter()
 client=OpenAI(base_url='http://127.0.0.1:8000/v1',api_key='EMPTY',timeout=600,max_retries=0,default_headers={'Accept-Encoding':'identity'})
 write_json(out/'config.json',{'video':'CoPfYGgzCkM','clip_starts':STARTS,'conditions':['presence_0','presence_1.5'],'added_rule':None,'presence_penalties':[0.0,1.5],'repetition_penalty':1.0,'temperature':.7,'top_p':.8,'top_k':20,'seed':42,'max_tokens':2048,'frames_per_clip':30,'automatic_retries':False,'order':'Alternate condition order across clips; both conditions are newly generated.','limitations':'Six selected diagnostic clips, one seed; timing may reflect prefix caching. Not a benchmark of semantic accuracy.'})
 try:
  for i,start in enumerate(STARTS):
   record=json.loads((project_join(ROOT, f'cache/CoPfYGgzCkM/clips_original_prompt/clip_{start:06d}.json')).read_text());monitor.question_id=f'clip_{start:06d}'
   with monitor.span('frame_preparation'):frames=get_frames(record)
   base=[{'type':'text','text':record['prompt']}];digests=[]
   for timestamp,img in frames:
    b=io.BytesIO();img.save(b,format='JPEG');data=b.getvalue();digests.append(hashlib.sha256(data).hexdigest())
    base.extend([{'type':'text','text':f'Video timestamp: {timestamp:.2f} seconds'},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(data).decode('ascii')}}])
   write_json(out/f'frames_{start:06d}.json',{'timestamps':record['frame_timestamps'],'jpeg_sha256':digests})
   order=['presence_0','presence_1.5'] if i%2==0 else ['presence_1.5','presence_0']
   for condition in order:
    content=copy.deepcopy(base)
    # Both conditions use the identical original paper prompt.
    write_json(out/f'prompt_{condition}.json',{'prompt':content[0]['text'],'sha256':hashlib.sha256(content[0]['text'].encode()).hexdigest()})
    presence=1.5 if condition=='presence_1.5' else 0.0
    print('GENERATE',start,condition,flush=True);begin=time.perf_counter()
    with monitor.span(condition):
     response=client.chat.completions.create(model='qwen3-vl-8b',messages=[{'role':'user','content':content}],max_tokens=2048,temperature=.7,top_p=.8,seed=42,presence_penalty=presence,extra_body={'top_k':20,'repetition_penalty':1.0})
    choice=response.choices[0];text=choice.message.content or ''
    row={'clip_start':start,'condition':condition,'presence_penalty':presence,'repetition_penalty':1.0,'seconds':time.perf_counter()-begin,'finish_reason':choice.finish_reason,'caption':text,'usage':response.usage.model_dump(mode='json') if response.usage else None,'metrics':repetition_metrics(text)}
    rows.append(row);write_json(out/f'clip_{start:06d}_{condition}.json',row)
    write_json(out/'progress.json',{'state':'running','completed':len(rows),'total':12,'elapsed_seconds':time.perf_counter()-origin})
    print('RESULT',start,condition,round(row['seconds'],2),row['finish_reason'],row['metrics'],flush=True)
  summary=[]
  for condition in ['presence_0','presence_1.5']:
   group=[x for x in rows if x['condition']==condition]
   summary.append({'condition':condition,'count':len(group),'normal_stop':sum(x['finish_reason']=='stop' for x in group),'hit_token_limit':sum(x['finish_reason']=='length' for x in group),'total_api_seconds':sum(x['seconds'] for x in group),'mean_api_seconds':statistics.mean(x['seconds'] for x in group),'mean_output_tokens':statistics.mean(x['usage']['completion_tokens'] for x in group),'mean_exact_duplicate_fraction':statistics.mean(x['metrics']['exact_duplicate_sentence_fraction'] for x in group)})
  write_json(out/'results.json',{'summary':summary,'rows':rows,'semantic_quality_note':'Normal termination and exact duplication are mechanical measures, not proof of correct or complete descriptions.'})
  write_json(out/'progress.json',{'state':'complete','completed':len(rows),'total':12,'elapsed_seconds':time.perf_counter()-origin});print('COMPLETE',json.dumps(summary),flush=True)
 except Exception as exc:
  write_json(out/'progress.json',{'state':'error','completed':len(rows),'total':12,'error':str(exc)});raise
 finally:monitor.close()
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args();run(Path(a.output))
