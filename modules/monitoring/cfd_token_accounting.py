"""Aggregate API-reported usage, counting each returned attempt exactly once."""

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

from collections import defaultdict
FIELDS=['prompt_tokens','completion_tokens','total_tokens','prompt_cache_hit_tokens','prompt_cache_miss_tokens']
def summarize_calls(calls):
 output={'api_responses':len(calls),'usage_missing_responses':sum(not isinstance(x.get('usage'),dict) for x in calls),'images_submitted':sum(x.get('images_submitted',0) for x in calls)}
 for field in FIELDS:
  values=[x['usage'][field] for x in calls if isinstance(x.get('usage'),dict) and type(x['usage'].get(field)) is int and x['usage'][field]>=0]
  output[field]=sum(values) if values else None
  output[field+'_reporting_responses']=len(values)
 image_values=[]
 for call in calls:
  usage=call.get('usage') or {};details=usage.get('prompt_tokens_details') or {};value=details.get('image_tokens')
  if type(value) is int and value>=0:image_values.append(value)
 output['image_input_tokens_reported']=sum(image_values) if image_values else None
 output['image_token_reporting_responses']=len(image_values)
 return output

def token_report(calls):
 questions=defaultdict(list);stages=defaultdict(list)
 for call in calls:
  context=call.get('context') or {};questions[context.get('question_id') or 'unattributed'].append(call);stages[context.get('stage') or 'unattributed'].append(call)
 return {'overall':summarize_calls(calls),'by_question':{k:summarize_calls(v) for k,v in questions.items()},'by_stage':{k:summarize_calls(v) for k,v in stages.items()},
 'accounting':'Only API-reported returned responses; JSON format retries included. Prompt tokens already include cache hits and any image tokens. Do not add those subcounts again. SDK/network attempts returning no usage cannot be accounted for. Unreported image/cache breakdowns remain null, not zero.'}
