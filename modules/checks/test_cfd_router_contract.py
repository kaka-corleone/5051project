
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

import unittest,copy,json
import test_cfd_pipeline as fixtures
from test_cfd_pipeline import answer,route,FakeClient
from cfd_json_output import JSONConstrainedClient,ROUTER_CONTRACT,JSON_CONTRACT
class RouterTests(unittest.TestCase):
 def make(self,values,**kw):
  h=fixtures.PipelineTests();self.addCleanup(h.doCleanups);return h.make_pipeline(values,**kw)
 def test_router_gets_only_its_system_contract(self):
  raw=FakeClient([route(False)]);client=JSONConstrainedClient(raw)
  client.create(model='mock',messages=[{'role':'system','content':ROUTER_CONTRACT},{'role':'user','content':'Could images help?'}])
  systems=[m['content'] for m in raw.requests[0]['messages'] if m['role']=='system'];self.assertEqual(systems,[ROUTER_CONTRACT]);self.assertNotIn(JSON_CONTRACT,systems);self.assertNotIn('Example of an uncertain answer',systems[0]);self.assertEqual(client.format_attempts[0]['json_contract_role'],'visual_need_router')
 def test_general_calls_keep_original_contract(self):
  raw=FakeClient([answer(True)]);client=JSONConstrainedClient(raw);client.create(model='mock',messages=[{'role':'user','content':ROUTER_CONTRACT}]);self.assertEqual(raw.requests[0]['messages'][0]['content'],JSON_CONTRACT)
 def test_bad_route_then_no_continues(self):
  p,c=self.make([answer(),answer(),answer(),route(False),answer(False,True)]);r=p.run('Question?',{'A':'One','B':'Two'})
  self.assertEqual(r['termination'],'budget_fallback');self.assertIsNone(r['error']);self.assertEqual(r['router_validation_retry_count'],1);self.assertEqual(r['frames_extracted'],0);self.assertEqual(len(c.requests),5)
  systems=[m['content'] for m in c.requests[2]['messages'] if m['role']=='system'];self.assertEqual(systems,[ROUTER_CONTRACT])
 def test_two_bad_routes_end_search_without_inferred_no(self):
  p,c=self.make([answer(),answer(),answer(),answer(),answer(False,True)]);r=p.run('Question?',{'A':'One','B':'Two'})
  self.assertIsNone(r['error']);self.assertEqual(r['search_stop_reason'],'router_invalid_after_bounded_retry');self.assertEqual(r['frames_extracted'],0);self.assertEqual(r['iterations'],1);self.assertEqual(r['answer']['Answer'],'A');self.assertTrue(r['answer_budget_prompts'][-1]['FINAL_FALLBACK'])
  rejected=[t for t in r['trace'] if t['role']=='router_selection_rejected'];self.assertEqual([t['will_retry'] for t in rejected],[True,False]);self.assertEqual(len(c.requests),5)
 def test_extra_router_field_filtered(self):
  p,c=self.make([answer(),answer(),dict(route(False),type='json_object'),answer(False,True)]);r=p.run('Question?',{'A':'One','B':'Two'});self.assertIsNone(r['error']);self.assertEqual(r['answer_field_filter_count'],1)
 def test_router_json_and_schema_share_two_call_budget(self):
  p,c=self.make([]);raw=FakeClient(['invalid json','still invalid']);p.client=JSONConstrainedClient(raw,retries=1)
  state={'trace':[],'frames_submitted':0};result=p._route('Question?',p.events[0],'Missing detail',state)
  self.assertIsNone(result);self.assertEqual(len(raw.requests),2);self.assertEqual(len(p.client.format_attempts),2)
  for req in raw.requests:self.assertEqual(req['messages'][0]['content'],ROUTER_CONTRACT)
 def test_valid_yes_still_extracts_frames(self):
  p,c=self.make([answer(),answer(),route(True),answer(True)]);r=p.run('Question?',{'A':'One','B':'Two'});self.assertEqual(r['termination'],'visual_confident');self.assertEqual(r['frames_extracted'],8)
 def test_invalid_router_field_type_is_corrected(self):
  bad=dict(route(False),Answer=['NO']);p,c=self.make([answer(),answer(),bad,route(False),answer(False,True)]);r=p.run('Question?',{'A':'One','B':'Two'});self.assertIsNone(r['error']);self.assertEqual(r['router_validation_retry_count'],1)
if __name__=='__main__':unittest.main()
