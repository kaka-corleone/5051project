"""Streaming cloud caption validation with at most one retry; never accept partial text."""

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

import copy,re,time
from collections import Counter
from types import SimpleNamespace
from cfd_caption_clips import write_json
RETRY_RULE=("\n\nDescribe each distinct visible action or state change only once. "
 "Do not describe an unchanged continuing action separately for every frame. "
 "Do not repeat or paraphrase an observation already described. "
 "Cover distinct visible changes chronologically, then end the response. Preserve all required output fields.")
REQUIRED=['SCENE_OVERVIEW:','LOCATION_SEQUENCE:','MAIN_ENTITIES:','KEY_OBJECTS:',
          'EVENT_FLOW','STATE_CHANGES:','PROMINENT_TEXT:','ANCHOR_MOMENTS','TAGS']
def repetition_info(text):
    parts=re.findall(r'[^.!?\n]+(?:[.!?](?=\s|$)|\n)',text)
    tail=[re.sub(r'\s+',' ',s.strip()).lower() for s in parts][-24:]
    count=Counter(tail);duplicates=len(tail)-len(count)
    return {'detected':len(tail)>=12 and max(count.values(),default=0)>=6 and duplicates/len(tail)>=.5,
            'window_sentences':len(tail),'maximum_frequency':max(count.values(),default=0),'duplicate_sentences':duplicates}
def generate_guarded(client,messages,kind,directory,audit=None):
    directory.mkdir(parents=True,exist_ok=False)
    attempts=[]
    for index in range(2):
        current=copy.deepcopy(messages)
        if index:
            content=current[0]['content']
            if not isinstance(content,list) or content[0].get('type')!='text':raise ValueError('Expected caption prompt followed by frames')
            content[0]['text']+=RETRY_RULE
        row={'attempt':index+1,'model':'deepseek-flash','max_tokens':4096,'temperature':0,
             'retry_prompt_rule':RETRY_RULE if index else None,'seconds':None,'finish_reason':None,
             'usage':None,'usage_complete':False,'text':'','accepted':False,'failure':None}
        started=time.perf_counter();chunks=None
        try:
            chunks=client.chat.completions.create(model='deepseek-flash',messages=current,max_tokens=4096,
                temperature=0,extra_body={'thinking':{'type':'disabled'}},stream=True,stream_options={'include_usage':True})
            for chunk in chunks:
                if getattr(chunk,'usage',None):
                    row['usage']=chunk.usage.model_dump(mode='json');row['usage_complete']=True
                for choice in chunk.choices:
                    row['text']+=getattr(choice.delta,'content',None) or ''
                    if choice.finish_reason:row['finish_reason']=choice.finish_reason
                info=repetition_info(row['text'])
                if info['detected']:
                    row.update(failure='repetition',repetition_detection=info,stream_aborted=True);break
            if row['failure'] is None:
                if row['finish_reason']!='stop':row['failure']='token_limit' if row['finish_reason']=='length' else 'incomplete_stream'
                elif not row['text'].strip():row['failure']='empty_caption'
                elif kind=='event':
                    missing=[k for k in REQUIRED if k not in row['text']]
                    if missing:row.update(failure='missing_event_sections',missing_sections=missing)
            row['accepted']=row['failure'] is None
        except Exception as exc:
            row.update(failure='api_or_stream_error',error_type=type(exc).__name__,error=str(exc))
        finally:
            if chunks is not None:
                try:chunks.close()
                except Exception as exc:row['close_error']=type(exc).__name__
            row['seconds']=time.perf_counter()-started
            attempts.append(row);write_json(directory/'attempts.json',attempts)
            if audit:audit(attempts)
        if row['accepted']:
            usage=SimpleNamespace(model_dump=lambda **kw:row['usage']) if row['usage'] else None
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=row['text']),finish_reason='stop')],
                usage=usage,caption_source='deepseek-flash',cloud_attempts=attempts)
    raise ValueError('Cloud caption failed both attempts: '+str([a['failure'] for a in attempts]))
