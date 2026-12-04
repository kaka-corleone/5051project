"""Experimental stopping guard; default CFD pipeline is unchanged."""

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

import re,json
from cfd_pipeline import CFDPipeline

def classify_valid(value):
 return isinstance(value,dict) and set(value)=={'Global_Comparison','Required_Scope','Reason'} and type(value['Global_Comparison']) is bool and all(isinstance(value[k],str) and value[k].strip() for k in ['Required_Scope','Reason'])
def validate_audit(value,memory,frames):
 required={'Scope_Sufficient','Evidence_Source','Evidence_Quotes','Missing_Evidence','Scope_Explanation'}
 if not isinstance(value,dict) or set(value)!=required:return False,'Scope checker returned an invalid schema.'
 if type(value['Scope_Sufficient']) is not bool or value['Evidence_Source'] not in ['text','frames','both']:return False,'Invalid scope verdict or evidence source.'
 if not isinstance(value['Evidence_Quotes'],list) or not all(isinstance(q,str) and q.strip() for q in value['Evidence_Quotes']):return False,'Invalid evidence quotes.'
 if not all(isinstance(value[k],str) for k in ['Missing_Evidence','Scope_Explanation']):return False,'Invalid scope explanation.'
 if not value['Scope_Sufficient']:return False,value['Missing_Evidence'] or value['Scope_Explanation'] or 'Comparison scope is not established.'
 normalized=' '.join(memory.split())
 if value['Evidence_Source'] in ['text','both']:
  if not value['Evidence_Quotes'] or any(' '.join(q.split()) not in normalized for q in value['Evidence_Quotes']):return False,'Supporting quote is missing or not present in the supplied memories.'
 if value['Evidence_Source'] in ['frames','both'] and not frames:return False,'Claimed visual evidence was not supplied.'
 if not value['Scope_Explanation'].strip():return False,'Comparison scope is not explained.'
 return True,''

class ScopeGuardPipeline(CFDPipeline):
 def _classify_scope(self,question,state):
  if 'scope_policy' in state:return state['scope_policy']
  prompt=("Classify the evidence scope required by this video question, independently of any answer. "
   "Global_Comparison=true only if it requires comparing candidates or aggregating evidence across multiple moments, groups, heats, or the video as a whole: global best/worst, fastest/slowest, most/least, total counts across time, or true earliest/latest occurrence. "
   "A local action, a causal question about one incident, or an ordinal that merely names the first/second group of games is not automatically a global comparison. "
   "Do not answer the question or select any option. Return only JSON with exactly: "
   'Global_Comparison (boolean), Required_Scope (string describing what must be compared), Reason (string).\nQuestion:\n'+question)
  value=self._call('scope_classification',prompt,state)
  if not classify_valid(value):
   value={'Global_Comparison':True,'Required_Scope':'Question-wide evidence coverage must be checked before a confident stop.','Reason':'Invalid scope classification; conservative guard enabled.'}
   state['trace'].append({'role':'scope_classification_invalid','action':'conservative_scope_check'})
  state['scope_policy']=value;return value
 def _check_scope(self,question,result,bank,frames,policy,state):
  memory=self._memory(bank)
  prompt=("Audit whether the supplied video evidence actually supports the FULL comparison scope of the question. "
   "Assess the proposed answer critically; confidence and a plausible explanation are not evidence. "
   "A winner/rank/time for one heat or subgroup does not establish the overall best. "
   "A single observed occurrence does not establish first/last/most across time. Missing competitors or intervals are unknown. "
   "Require an explicit overall summary or evidence sufficient to compare all relevant candidates within the requested scope. "
   "Do not use outside knowledge, option wording, or assumptions to fill missing data. "
   "Evidence_Quotes must contain exact excerpts from the supplied memories when Evidence_Source is text or both. "
   "Use Evidence_Source=frames only when the attached frames independently establish full scope; describe why in Scope_Explanation. "
   "Do not change the selected answer: decide whether this proposed answer is supported at the requested scope. "
   "Return JSON with exactly: Scope_Sufficient (boolean), Evidence_Source (text/frames/both), Evidence_Quotes (list of strings), Missing_Evidence (string), Scope_Explanation (string).\n"
   + 'Required scope:\n'+policy['Required_Scope']+'\nQuestion:\n'+question+'\nProposed answer:\n'+json.dumps(result,ensure_ascii=False)+'\nSupplied memories:\n'+memory)
  audit=self._call('scope_check',prompt,state,frames)
  ok,gap=validate_audit(audit,memory,frames)
  state.setdefault('scope_checks',[]).append({'answer_role':state.get('_scope_answer_role'),'verdict':audit,'accepted_scope':ok,'validation_gap':gap})
  return ok,gap
 def _answer(self,role,question,options,bank,frames,state,fallback=False):
  policy=self._classify_scope(question,state)
  result=super()._answer(role,question,options,bank,frames,state,fallback=fallback)
  if not policy['Global_Comparison']:return result
  if not result['Confidence']:
   if not fallback:
    result=dict(result,Reason=result['Reason']+'\nComparison scope required: '+policy['Required_Scope']+'. Retrieve evidence covering that scope, not merely one local result.')
   return result
  state['_scope_answer_role']=role
  ok,gap=self._check_scope(question,result,bank,frames,policy,state)
  fine_read=bool(state['clip_memory_reads'])
  if ok and fine_read:return result
  reasons=[]
  if not fine_read:reasons.append('A global comparison cannot terminate before at least one fine-grained clip-memory pass.')
  if not ok:reasons.append(gap)
  reasons.append('Continue searching for evidence covering: '+policy['Required_Scope'])
  reason=' '.join(reasons)
  state.setdefault('scope_guard_events',[]).append({'role':role,'original_answer':result,'reason':reason,'fine_memory_read':fine_read,'scope_sufficient':ok,'fallback':fallback})
  if fallback:
   # Budget exhausted: keep a legal option, but never certify unsupported certainty.
   return dict(result,Confidence=False,Reason='Evidence scope remains insufficient. '+reason+' Best-supported uncertain choice: '+result['Reason'])
  return {'Confidence':False,'Answer':'No Answer','Time Period':'No Time','Reason':reason}
