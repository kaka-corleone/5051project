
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

import copy,json,unittest
from types import SimpleNamespace
from cfd_json_output import JSONConstrainedClient, repair_premature_answer_close
from cfd_pipeline import validate_answer
class JSONTests(unittest.TestCase):
 def make(self,values):
  calls=[]
  def create(**kwargs):
   calls.append(copy.deepcopy(kwargs));value=values.pop(0)
   return SimpleNamespace(choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=value))])
  raw=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
  return JSONConstrainedClient(raw),calls
 def test_api_constraint_and_prompt(self):
  client,calls=self.make(['{}']);message=[{'role':'user','content':'Original task'}]
  client.create(model='test',messages=message)
  self.assertEqual(calls[0]['response_format'],{'type':'json_object'})
  self.assertIn('JSON',calls[0]['messages'][0]['content'])
  self.assertEqual(calls[0]['messages'][1],message[0]);self.assertEqual(len(message),1)
 def test_empty_response_retried_once(self):
  client,calls=self.make(['   ','{}']);client.create(model='test',messages=[])
  self.assertEqual(len(calls),2);self.assertFalse(client.format_attempts[0]['valid_json_object'])
  self.assertTrue(client.format_attempts[1]['valid_json_object'])
 def test_no_unbounded_retry(self):
  client,calls=self.make(['invalid','invalid'])
  with self.assertRaises(ValueError):client.create(model='test',messages=[])
  self.assertEqual(len(calls),2)
 def test_array_is_not_object(self):
  client,calls=self.make(['[]','{}']);client.create(model='test',messages=[])
  self.assertEqual(len(calls),2)
 def test_wrong_field_type_still_rejected(self):
  with self.assertRaises(ValueError):validate_answer({'Confidence':'true','Answer':'A','Time Period':[[0,1]],'Reason':'evidence'},{'A':'one'},10)
 def test_intervals_in_json_arrays(self):
  answer={'Confidence':True,'Answer':'A','Time Period':[[0,1]],'Reason':'evidence'}
  self.assertEqual(validate_answer(answer,{'A':'one'},10),answer)

 def malformed(self, reason='Direct visual evidence'):
  return '{"Confidence": true, "Answer": "C", "Time Period": [[793.543, 807.265]]}, "Reason": ' + json.dumps(reason) + '}'
 def test_known_close_repair_preserves_values(self):
  raw=self.malformed('A quote " and braces } { remain intact')
  fixed=repair_premature_answer_close(raw)
  self.assertEqual(json.loads(fixed),{'Confidence':True,'Answer':'C','Time Period':[[793.543,807.265]],'Reason':'A quote " and braces } { remain intact'})
  self.assertEqual(len(raw)-len(fixed),1)
 def test_repair_avoids_api_retry_and_audits_raw(self):
  raw=self.malformed();client,calls=self.make([raw])
  response=client.create(model='test',messages=[])
  self.assertEqual(len(calls),1)
  self.assertEqual(json.loads(response.choices[0].message.content)['Answer'],'C')
  log=client.format_attempts[0]
  self.assertEqual(log['raw_output'],raw)
  self.assertTrue(log['format_repaired']);self.assertFalse(log['valid_json_object'])
  self.assertEqual(log['normalized_output'],response.choices[0].message.content)
 def test_unrelated_malformed_json_not_repaired(self):
  invalid=[self.malformed()+' extra',self.malformed()[:-1],self.malformed().replace('"Reason"','"Other"'),self.malformed().replace('"Answer": "C"','"Answer": "C", "Answer": "D"'),self.malformed().replace('true','"true"')]
  for raw in invalid:
   with self.subTest(raw=raw):
    with self.assertRaises(ValueError):repair_premature_answer_close(raw)
 def test_valid_output_unchanged(self):
  raw='{"Answer":"C"}';client,calls=self.make([raw])
  self.assertEqual(client.create(model='test',messages=[]).choices[0].message.content,raw)
  self.assertFalse(client.format_attempts[0]['format_repaired'])
 def test_truncated_response_not_repaired(self):
  raw=self.malformed();client,calls=self.make([raw,raw])
  original=client.client.chat.completions.create
  def truncated(**kwargs):
   result=original(**kwargs);result.choices[0].finish_reason='length';return result
  client.client.chat.completions.create=truncated
  with self.assertRaises(ValueError):client.create(model='test',messages=[])
  self.assertTrue(all(not a['format_repaired'] for a in client.format_attempts))

if __name__=='__main__':unittest.main()
