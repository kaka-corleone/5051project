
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

import unittest,json
import test_cfd_pipeline as fixtures
from test_cfd_pipeline import answer,route
from cfd_pipeline import Config,filter_answer_fields,validate_answer
class ContractTests(unittest.TestCase):
 def make(self,outputs,**kw):
  helper=fixtures.PipelineTests();self.addCleanup(helper.doCleanups);return helper.make_pipeline(outputs,**kw)
 def test_extra_fields_removed_without_changing_answer(self):
  original=dict(answer(True),type='json_object',debug={'note':'extra'})
  p,c=self.make([original]);r=p.run('Question?',{'A':'One','B':'Two'})
  self.assertEqual(r['answer'],answer(True));self.assertIsNone(r['error']);self.assertEqual(r['answer_field_filter_count'],1);self.assertEqual(len(c.requests),1)
  event=next(x for x in r['trace'] if x['role']=='answer_fields_filtered');self.assertEqual(event['discarded_fields'],{'type':'json_object','debug':{'note':'extra'}})
  self.assertIn('"type"',r['trace'][0]['raw_output'])
 def test_normal_refusal_with_extra_field_can_continue(self):
  p,c=self.make([dict(answer(),type='json_object'),answer(True)]);r=p.run('Question?',{'A':'One','B':'Two'})
  self.assertEqual(r['termination'],'clip_confident');self.assertEqual(r['answer_attempt_count'],2);self.assertEqual(r['uncertain_answer_count'],1)
  self.assertEqual(r['answer_budget_prompts'][0]['retrieval_round'],0);self.assertEqual(r['answer_budget_prompts'][1]['retrieval_round'],1);self.assertEqual(r['answer_budget_prompts'][1]['consecutive_uncertain_answers'],1)
 def test_round_limit_reaches_explicit_fallback(self):
  outputs=[answer(),{'event_id':0},answer(),route(False),{'event_id':1},answer(),route(False),answer(False,True)]
  p,c=self.make(outputs,count=3,config=Config(max_iterations=2));r=p.run('Question?',{'A':'One','B':'Two'})
  self.assertEqual(r['iterations'],2);self.assertEqual(r['termination'],'budget_fallback');final=r['answer_budget_prompts'][-1]
  self.assertTrue(final['FINAL_FALLBACK']);self.assertEqual(final['budget_remaining_rounds'],0);self.assertEqual(final['consecutive_uncertain_answers'],3);self.assertEqual(r['answer_attempt_count'],4)
  prompt=c.requests[-1]['messages'][0]['content'][-1]['text'];self.assertIn('FINAL_FALLBACK=true',prompt);self.assertIn('"retrieval_round": 2',prompt)
 def test_final_no_answer_gets_one_correction(self):
  p,c=self.make([answer(),answer(),route(False),answer(),answer(False,True)]);r=p.run('Question?',{'A':'One','B':'Two'})
  self.assertEqual(r['answer']['Answer'],'A');self.assertFalse(r['answer']['Confidence']);self.assertEqual(r['answer_validation_retry_count'],1);self.assertEqual(r['answer_attempt_count'],3)
  rejected=[x for x in r['trace'] if x['role']=='answer_validation_rejected'];self.assertEqual(len(rejected),1);self.assertTrue(rejected[0]['will_retry']);self.assertEqual(len(c.requests),5)
 def test_bad_fallback_twice_stops_without_inventing_letter(self):
  p,c=self.make([answer(),answer(),route(False),answer(),answer()])
  with self.assertRaises(ValueError):p.run('Question?',{'A':'One','B':'Two'})
  self.assertEqual(len(c.requests),5);self.assertEqual(p.last_record['answer']['Answer'],'No Answer');self.assertIsNotNone(p.last_record['error'])
 def test_missing_field_not_fabricated(self):
  incomplete=answer(True);incomplete.pop('Reason');p,c=self.make([incomplete,answer(True)]);r=p.run('Question?',{'A':'One','B':'Two'})
  self.assertEqual(r['answer_validation_retry_count'],1);self.assertEqual(r['answer_attempt_count'],1);self.assertEqual(len(c.requests),2)
 def test_whitelist_does_not_coerce_invalid_types(self):
  state={'trace':[]};value=dict(answer(True),Confidence='true',type='json_object');clean=filter_answer_fields(value,state,'story_answer')
  with self.assertRaises(ValueError):validate_answer(clean,{'A':'One'},55)
 def test_invalid_answer_container_gets_bounded_correction(self):
  bad=dict(answer(True),Answer=['A']);p,c=self.make([bad,answer(True)]);r=p.run('Question?',{'A':'One','B':'Two'})
  self.assertEqual(r['answer']['Answer'],'A');self.assertEqual(r['answer_validation_retry_count'],1)
 def test_early_search_exhaustion_reports_actual_round(self):
  p,c=self.make([answer(),answer(),route(False),answer(False,True)],config=Config(max_iterations=5));r=p.run('Question?',{'A':'One','B':'Two'})
  prompt=r['answer_budget_prompts'][-1];self.assertEqual(prompt['retrieval_round'],1);self.assertEqual(prompt['budget_remaining_rounds'],4);self.assertEqual(prompt['available_further_search_rounds'],0);self.assertEqual(prompt['search_stop_reason'],'all_events_explored')
if __name__=='__main__':unittest.main()
