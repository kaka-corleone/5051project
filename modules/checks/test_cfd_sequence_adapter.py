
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
from types import SimpleNamespace
from cfd_sequence_adapter import prepare_sequence_inputs
from cfd_sequence_tool import run_tool
class AdapterTests(unittest.TestCase):
 def client(self,outputs):
  calls=[]
  def create(**kwargs):
   calls.append(kwargs);return SimpleNamespace(choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=json.dumps(outputs.pop(0))))])
  return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))),calls
 def test_grounding_and_exact_quote_guard(self):
  compiled={'facts_catalog':{'door_open':'The door is open'},'options':{'A':[{'all_of':[{'fact':'door_open','value':True}]}]}}
  client,calls=self.client([{'facts':{'condition_0':{'value':True,'evidence':['invented quote']}}}])
  args,metadata=prepare_sequence_inputs(client,'test',{'A':'Open door'},[{'timestamp_seconds':1,'description':'The door is open.'}],[1])
  self.assertIsNone(args['observations'][0]['facts']['condition_0']['value'])
  self.assertEqual(run_tool(args)['status'],'insufficient_evidence')
  self.assertEqual(len(metadata['quote_validation_downgrades']),1)
  self.assertEqual(calls[0]['response_format']['type'],'json_schema')
  self.assertNotIn('"A"',calls[0]['messages'][0]['content'])
 def test_bad_step_count_stops_before_grounding(self):
  parsed={'facts_catalog':{'x':'x'},'options':{'A':[{'all_of':[{'fact':'x','value':True}]}]}}
  client,calls=self.client([parsed])
  with self.assertRaises(ValueError):prepare_sequence_inputs(client,'test',{'A':'x then x'},[],[1,2])
  self.assertEqual(len(calls),0)
if __name__=='__main__':unittest.main()
