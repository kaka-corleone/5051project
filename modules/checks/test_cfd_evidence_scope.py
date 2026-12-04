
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

import unittest
from unittest.mock import patch
from cfd_pipeline import CFDPipeline
from cfd_evidence_scope import ScopeGuardPipeline,validate_audit
class Tests(unittest.TestCase):
 def fixture(self,global_comparison=True,fine=False,sufficient=True,quote='Overall standings: Alpha 10, Beta 12.'):
  p=object.__new__(ScopeGuardPipeline);p._memory=lambda bank:'Overall standings: Alpha 10, Beta 12.';calls=[]
  def call(role,prompt,state,frames=()):
   calls.append(role)
   if role=='scope_classification':return {'Global_Comparison':global_comparison,'Required_Scope':'All relevant competitors across the video.','Reason':'Question scope.'}
   return {'Scope_Sufficient':sufficient,'Evidence_Source':'text','Evidence_Quotes':[quote] if sufficient else [],'Missing_Evidence':'' if sufficient else 'Only a local group result is available.','Scope_Explanation':'Overall summary supports full comparison.' if sufficient else 'Local result cannot establish the overall winner.'}
  p._call=call;state={'trace':[],'clip_memory_reads':[{'event_id':7}] if fine else []}
  answer={'Confidence':True,'Answer':'A','Time Period':[[0,1]],'Reason':'Proposed answer.'}
  return p,state,answer,calls
 def answer(self,p,state,a,role='story_answer',fallback=False):
  with patch.object(CFDPipeline,'_answer',return_value=a):return p._answer(role,'Which candidate performed best?',{'A':'Alpha','B':'Beta'},{},[],state,fallback=fallback)
 def test_local_question_can_stop_coarse(self):
  p,s,a,c=self.fixture(global_comparison=False);self.assertEqual(self.answer(p,s,a),a);self.assertEqual(c,['scope_classification'])
 def test_global_requires_fine_even_when_audit_passes(self):
  p,s,a,c=self.fixture();r=self.answer(p,s,a);self.assertFalse(r['Confidence']);self.assertEqual(r['Answer'],'No Answer');self.assertEqual(r['Time Period'],'No Time')
 def test_local_scope_gap_reaches_retrieval_reason(self):
  p,s,a,c=self.fixture(sufficient=False);r=self.answer(p,s,a);self.assertIn('local group',r['Reason']);self.assertTrue(s['scope_guard_events'])
 def test_full_scope_after_fine_can_stop(self):
  p,s,a,c=self.fixture(fine=True);self.assertEqual(self.answer(p,s,a,'clip_answer'),a)
 def test_reading_irrelevant_fine_is_not_enough(self):
  p,s,a,c=self.fixture(fine=True,sufficient=False);self.assertFalse(self.answer(p,s,a,'clip_answer')['Confidence'])
 def test_invented_quote_is_rejected(self):
  p,s,a,c=self.fixture(fine=True,quote='This sentence is absent.');self.assertFalse(self.answer(p,s,a,'clip_answer')['Confidence'])
 def test_fallback_keeps_legal_option_without_certainty(self):
  p,s,a,c=self.fixture(fine=True,sufficient=False);r=self.answer(p,s,a,'fallback',True);self.assertEqual(r['Answer'],'A');self.assertFalse(r['Confidence'])
 def test_classification_once_per_question_state(self):
  p,s,a,c=self.fixture(global_comparison=False);self.answer(p,s,a);self.answer(p,s,a,'clip_answer');self.assertEqual(c.count('scope_classification'),1)
 def test_already_uncertain_not_audited(self):
  p,s,a,c=self.fixture();a={'Confidence':False,'Answer':'No Answer','Time Period':'No Time','Reason':'Missing detail.'};r=self.answer(p,s,a);self.assertEqual(c,['scope_classification']);self.assertIn('Comparison scope required',r['Reason'])
 def test_claiming_unsupplied_frames_rejected(self):
  v={'Scope_Sufficient':True,'Evidence_Source':'frames','Evidence_Quotes':[],'Missing_Evidence':'','Scope_Explanation':'Visible summary.'};self.assertFalse(validate_audit(v,'',[])[0])
if __name__=='__main__':unittest.main()
