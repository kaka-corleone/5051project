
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
from cfd_token_accounting import summarize_calls,token_report
from cfd_json_output import JSONConstrainedClient
class TokenTests(unittest.TestCase):
 def test_prompt_subcounts_not_double_counted(self):
  calls=[{'usage':{'prompt_tokens':10,'completion_tokens':4,'total_tokens':14,'prompt_cache_hit_tokens':6,'prompt_cache_miss_tokens':4}}, {'usage':{'prompt_tokens':20,'completion_tokens':5,'total_tokens':25,'prompt_cache_hit_tokens':10,'prompt_cache_miss_tokens':10}}]
  result=summarize_calls(calls)
  self.assertEqual(result['prompt_tokens'],30);self.assertEqual(result['completion_tokens'],9);self.assertEqual(result['total_tokens'],39)
  self.assertEqual(result['prompt_cache_hit_tokens'],16)
 def test_unreported_breakdown_is_unknown(self):
  result=summarize_calls([{'usage':{'prompt_tokens':10,'completion_tokens':2,'total_tokens':12},'images_submitted':2}])
  self.assertEqual(result['images_submitted'],2);self.assertIsNone(result['image_input_tokens_reported']);self.assertIsNone(result['prompt_cache_hit_tokens'])
 def test_missing_usage(self):
  result=summarize_calls([{'usage':None}]);self.assertEqual(result['usage_missing_responses'],1);self.assertIsNone(result['total_tokens'])
 def test_retry_usage_and_context_saved(self):
  values=iter([('invalid',10,2),('{}',20,3)])
  def create(**kwargs):
   raw,pt,ct=next(values);return SimpleNamespace(model='test',usage={'prompt_tokens':pt,'completion_tokens':ct,'total_tokens':pt+ct},choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=raw))])
  base=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
  client=JSONConstrainedClient(base);client.context_provider=lambda:{'question_id':'Q11','stage':'visual_answer'}
  client.create(model='test',messages=[{'role':'user','content':[{'type':'image_url','image_url':{'url':'data:TEST'}}]}])
  report=token_report(client.format_attempts)
  self.assertEqual(report['overall']['total_tokens'],35);self.assertEqual(report['overall']['images_submitted'],2)
  self.assertEqual(report['by_question']['Q11']['api_responses'],2)
  self.assertEqual(report['by_stage']['visual_answer']['total_tokens'],35)
if __name__=='__main__':unittest.main()
