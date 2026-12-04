"""Optional local semantic adapter for EXPLICIT delimited option lists.
Positive text support only: absence is not inferred. The general core also accepts reviewed false facts.
"""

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

import json,time
from cfd_sequence_tool import match_sequence

def parse_delimited_options(options,expected_steps,delimiter=','):
 if not isinstance(delimiter,str) or not delimiter:raise ValueError('An explicit sequence delimiter is required')
 catalog={};compiled={};by_text={}
 for letter,text in options.items():
  if not isinstance(text,str):raise ValueError('Option text must be a string')
  clauses=[clause.strip() for clause in text.split(delimiter)]
  if len(clauses)!=expected_steps or not all(clauses):raise ValueError('Option is not the declared delimited sequence; supply structured clauses instead')
  steps=[]
  for clause in clauses:
   normalized=' '.join(clause.lower().split())
   if normalized not in by_text:
    key='condition_'+str(len(by_text));by_text[normalized]=key;catalog[key]=clause
   key=by_text[normalized];steps.append({'all_of':[{'fact':key,'value':True}]})
  compiled[letter]=steps
 return catalog,compiled

def prepare_sequence_inputs(client,model,options,descriptions,target_times_seconds,trace=None,delimiter=','):
 trace=trace if trace is not None else []
 catalog,compiled=parse_delimited_options(options,len(target_times_seconds),delimiter)
 if len(catalog)>32:raise ValueError('Too many conditions for this lightweight adapter')
 match_sequence([{'timestamp_seconds':t,'facts':{}} for t in target_times_seconds],compiled,target_times_seconds)
 observations=[];downgrades=[]
 for item in descriptions:
  timestamp=item['timestamp_seconds'];description=item['description']
  text='\n'.join(description.values()) if isinstance(description,dict) else description
  if not isinstance(text,str):raise ValueError('Description must be text or an object of text fields')
  fact_schema={'type':'object','properties':{'value':{'type':['boolean','null']},'evidence':{'type':'array','items':{'type':'string'}}},'required':['value','evidence'],'additionalProperties':False}
  schema={'type':'object','properties':{'facts':{'type':'object','properties':{key:fact_schema for key in catalog},'required':list(catalog),'additionalProperties':False}},'required':['facts'],'additionalProperties':False}
  prompt=('For each condition, decide whether it is EXPLICITLY SUPPORTED by ONLY the observation description below. '
   'This is positive evidence extraction, not answering a multiple-choice question. No other times or answer options are provided. '
   'Return one JSON object with facts mapping each condition ID to value and evidence. '
   'Use true only if every stated attribute is supported, otherwise null. Never infer an absent object from an unmentioned object. '
   'Evidence is a list of SHORT EXACT CONTIGUOUS QUOTES copied from the description; combine separate exact quotes when needed to support a compound condition. No ellipses. '
   'The condition list is unordered; its order is not a temporal sequence. '
   'Conditions: '+json.dumps(catalog,ensure_ascii=False)+'\nObservation description:\n'+text)
  start=time.perf_counter();response=client.chat.completions.create(model=model,messages=[{'role':'user','content':prompt}],response_format={'type':'json_schema','json_schema':{'name':'sequence_grounding','strict':True,'schema':schema}},temperature=0,max_tokens=3072)
  raw=response.choices[0].message.content;trace.append({'stage':'ground_observation_'+str(timestamp),'raw_output':raw,'seconds':time.perf_counter()-start,'finish_reason':response.choices[0].finish_reason})
  if response.choices[0].finish_reason!='stop':raise ValueError('Semantic adapter output truncated')
  result=json.loads(raw)
  if not isinstance(result,dict) or set(result)!={'facts'} or not isinstance(result['facts'],dict):raise ValueError('Invalid facts response')
  facts={}
  for key in catalog:
   entry=result['facts'].get(key,{'value':None,'evidence':[]})
   if not isinstance(entry,dict) or (entry.get('value') is not None and type(entry.get('value')) is not bool):raise ValueError('Invalid fact value')
   value=entry.get('value');quotes=entry.get('evidence',[])
   valid=isinstance(quotes,list) and bool(quotes) and all(isinstance(q,str) and q.strip() and q in text for q in quotes)
   if value is not None and (value is False or not valid):
    downgrades.append({'timestamp_seconds':timestamp,'fact':key,'reason':'Negative inference or evidence not copied exactly from source'});value=None;quotes=[]
   facts[key]={'value':value,'evidence':json.dumps(quotes,ensure_ascii=False) if valid else '', 'source':'independent_timestamp_description@'+str(timestamp)}
  observations.append({'timestamp_seconds':timestamp,'facts':facts})
 return {'observations':observations,'options':compiled,'target_times_seconds':target_times_seconds,'tolerance_seconds':1.0}, {'facts_catalog':catalog,'quote_validation_downgrades':downgrades,'option_parser':'Explicit caller-declared delimiter; no inferred step boundaries','negative_policy':'No negative facts inferred by this text adapter; missing and unsupported stay unknown'}
