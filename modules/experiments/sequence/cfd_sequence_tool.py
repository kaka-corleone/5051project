"""Deterministic three-valued ordered-evidence matching. No model calls or answer keys."""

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

import argparse,json,math,re

def _number(value):
 return type(value) in (int,float) and math.isfinite(value) and value>=0

def match_sequence(observations,options,target_times_seconds=None,tolerance_seconds=1.0):
 """Match ordered per-time evidence to options containing equally ordered all_of clauses.
 Known facts require a nonempty evidence quote. Missing/None facts stay unknown.
 Explicit target order is preserved; otherwise chronological observation order is used.
 A unique supported option is a candidate, not automatic factual correctness.
 """
 if not _number(tolerance_seconds):raise ValueError('tolerance_seconds must be finite and nonnegative')
 if not isinstance(observations,list) or not observations:raise ValueError('observations must be a nonempty list')
 seen=set()
 for observation in observations:
  if not isinstance(observation,dict) or not _number(observation.get('timestamp_seconds')):raise ValueError('Invalid observation timestamp')
  timestamp=observation['timestamp_seconds']
  if timestamp in seen:raise ValueError('Duplicate observation timestamps must be consolidated first')
  seen.add(timestamp)
  if not isinstance(observation.get('facts'),dict):raise ValueError('Observation facts must be an object')
  for fact,value in observation['facts'].items():
   if not isinstance(fact,str) or not fact:raise ValueError('Invalid fact ID')
   if not isinstance(value,dict) or 'value' not in value:raise ValueError('Each fact needs value and evidence')
   if value['value'] is not None and type(value['value']) is not bool:raise ValueError('Fact value must be true, false or null')
   if value['value'] is not None and (not isinstance(value.get('evidence'),str) or not value['evidence'].strip()):raise ValueError('Known facts need an evidence quote')
 targets=sorted(seen) if target_times_seconds is None else target_times_seconds
 if not isinstance(targets,list) or not targets or not all(_number(t) for t in targets):raise ValueError('Invalid target times')
 if not isinstance(options,dict) or not options:raise ValueError('options must be a nonempty object')
 aligned=[]
 for target in targets:
  candidates=[x for x in observations if abs(x['timestamp_seconds']-target)<=tolerance_seconds]
  candidates.sort(key=lambda x:abs(x['timestamp_seconds']-target))
  tied=len(candidates)>1 and abs(abs(candidates[0]['timestamp_seconds']-target)-abs(candidates[1]['timestamp_seconds']-target))<1e-9
  observation=None if not candidates or tied else candidates[0]
  aligned.append({'target_seconds':target,'observation':observation,'alignment':'ambiguous' if tied else 'missing' if not candidates else 'matched'})
 results={}
 for letter,steps in options.items():
  if not isinstance(letter,str) or not letter:raise ValueError('Invalid option ID')
  if not isinstance(steps,list) or len(steps)!=len(targets):raise ValueError('Each option must have one step per requested time')
  comparisons=[]
  for index,(step,slot) in enumerate(zip(steps,aligned)):
   if not isinstance(step,dict) or set(step)!={'all_of'} or not isinstance(step['all_of'],list) or not step['all_of']:raise ValueError('Each step needs a nonempty all_of list')
   checks=[];requirements={}
   for requirement in step['all_of']:
    if not isinstance(requirement,dict) or set(requirement)!={'fact','value'} or not isinstance(requirement['fact'],str) or not requirement['fact'] or type(requirement['value']) is not bool:raise ValueError('Invalid fact requirement')
    fact,expected=requirement['fact'],requirement['value']
    if fact in requirements and requirements[fact]!=expected:raise ValueError('Contradictory requirements within an option step')
    requirements[fact]=expected
    observed=(slot['observation'] or {}).get('facts',{}).get(fact,{'value':None})
    value=observed['value'];status='unknown' if value is None else 'supported' if value==expected else 'conflict'
    checks.append({'fact':fact,'expected':expected,'observed':value,'status':status,'evidence':observed.get('evidence'),'source':observed.get('source')})
   statuses=[x['status'] for x in checks]
   status='conflict' if 'conflict' in statuses else 'unknown' if 'unknown' in statuses else 'supported'
   comparisons.append({'step_index':index,'target_seconds':slot['target_seconds'],'actual_seconds':slot['observation']['timestamp_seconds'] if slot['observation'] else None,'alignment':slot['alignment'],'status':status,'checks':checks})
  statuses=[x['status'] for x in comparisons]
  status='conflict' if 'conflict' in statuses else 'unknown' if 'unknown' in statuses else 'supported'
  results[letter]={'status':status,'steps':comparisons}
 supported=[k for k,v in results.items() if v['status']=='supported'];unresolved=[k for k,v in results.items() if v['status']=='unknown']
 status='unique_supported' if len(supported)==1 else 'ambiguous' if len(supported)>1 else 'insufficient_evidence' if unresolved else 'no_match'
 selected=supported[0] if len(supported)==1 else None
 return {'status':status,'selected_option':selected,'supported_options':supported,'unresolved_options':unresolved,
  'requires_verification':status!='unique_supported' or bool(unresolved),'target_times_seconds':targets,'tolerance_seconds':tolerance_seconds,'options':results,
  'scope':'Checks supplied structured facts and order only. A selected option is evidence-supported under these inputs, not proof the perception or semantic translation was correct.'}

FACT_SCHEMA={'type':'object','properties':{'value':{'type':['boolean','null']},'evidence':{'type':'string'},'source':{'type':'string'}},'required':['value'],'additionalProperties':False}
TOOL_SPEC={'type':'function','function':{'name':'match_sequence','description':'Compare timestamped structured observations with ordered option requirements. Missing evidence stays unknown. Returns per-step support/conflict/unknown and a candidate only when exactly one option is fully supported. Inspect requires_verification before using its result.',
 'parameters':{'type':'object','properties':{
  'observations':{'type':'array','minItems':1,'items':{'type':'object','properties':{'timestamp_seconds':{'type':'number','minimum':0},'facts':{'type':'object','additionalProperties':FACT_SCHEMA}},'required':['timestamp_seconds','facts']}},
  'options':{'type':'object','additionalProperties':{'type':'array','items':{'type':'object','properties':{'all_of':{'type':'array','minItems':1,'items':{'type':'object','properties':{'fact':{'type':'string'},'value':{'type':'boolean'}},'required':['fact','value'],'additionalProperties':False}}},'required':['all_of'],'additionalProperties':False}}},
  'target_times_seconds':{'type':'array','minItems':1,'items':{'type':'number','minimum':0}},'tolerance_seconds':{'type':'number','minimum':0,'default':1.0}},'required':['observations','options'],'additionalProperties':False}}}

def run_tool(arguments):
 if not isinstance(arguments,dict):raise ValueError('Tool arguments must be an object')
 return match_sequence(**arguments)

if __name__=='__main__':
 from pathlib import Path
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--input',required=True);parser.add_argument('--output');args=parser.parse_args()
 result=run_tool(json.loads(Path(args.input).read_text()))
 text=json.dumps(result,ensure_ascii=False,indent=2)
 if args.output:Path(args.output).write_text(text)
 else:print(text)
