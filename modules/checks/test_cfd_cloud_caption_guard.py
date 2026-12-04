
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

import unittest,tempfile,json,copy
from pathlib import Path
from types import SimpleNamespace as NS
from cfd_cloud_caption_guard import generate_guarded,repetition_info,REQUIRED,RETRY_RULE
class Stream:
 def __init__(self,text,finish='stop',error=False):self.text=text;self.finish=finish;self.closed=False;self.read_chars=0;self.error=error
 def __iter__(self):
  for i in range(0,len(self.text),20):
   self.read_chars+=len(self.text[i:i+20]);yield NS(choices=[NS(delta=NS(content=self.text[i:i+20]),finish_reason=None)],usage=None)
  if self.error:raise RuntimeError('fake transport failure')
  yield NS(choices=[NS(delta=NS(content=''),finish_reason=self.finish)],usage=None)
  yield NS(choices=[],usage=NS(model_dump=lambda **kw:{'prompt_tokens':10,'completion_tokens':5,'total_tokens':15}))
 def close(self):self.closed=True
class Client:
 def __init__(self,streams):self.streams=streams;self.calls=[];self.chat=NS(completions=NS(create=self.create))
 def create(self,**kw):self.calls.append(copy.deepcopy(kw));return self.streams[len(self.calls)-1]
class Tests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.out=Path(self.t.name)/'diagnostics';self.messages=[{'role':'user','content':[{'type':'text','text':'Original prompt.'},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,test'}}]}]
 def test_clean_stop(self):
  stream=Stream('A runner crosses the finish line.');c=Client([stream]);r=generate_guarded(c,self.messages,'clip',self.out)
  self.assertEqual(len(c.calls),1);self.assertTrue(stream.closed);self.assertTrue(r.cloud_attempts[0]['usage_complete'])
 def test_loop_cancel_and_retry(self):
  stream=Stream('A runner walks forward. '*300);c=Client([stream,Stream('A runner stops beside a barrier.')]);original=copy.deepcopy(self.messages)
  r=generate_guarded(c,self.messages,'clip',self.out)
  self.assertLess(stream.read_chars,len(stream.text));self.assertTrue(stream.closed);self.assertEqual(r.cloud_attempts[0]['failure'],'repetition');self.assertFalse(r.cloud_attempts[0]['usage_complete']);self.assertEqual(c.calls[0]['messages'],original);self.assertEqual(self.messages,original)
  self.assertEqual(c.calls[1]['messages'][0]['content'][1],original[0]['content'][1]);self.assertIn(RETRY_RULE,c.calls[1]['messages'][0]['content'][0]['text'])
 def test_retry_budget(self):
  c=Client([Stream('A runner walks. '*100),Stream('A runner walks. '*100)])
  with self.assertRaises(ValueError):generate_guarded(c,self.messages,'clip',self.out)
  self.assertEqual(len(c.calls),2);rows=json.loads((self.out/'attempts.json').read_text());self.assertTrue(all(not a['accepted'] for a in rows))
 def test_length_is_rejected(self):
  c=Client([Stream('A runner walks.',finish='length'),Stream('A runner stops.')]);r=generate_guarded(c,self.messages,'clip',self.out);self.assertEqual(r.cloud_attempts[0]['failure'],'token_limit')
 def test_event_fields(self):
  c=Client([Stream('A runner walks.'),Stream('\n'.join(k+' visible.' for k in REQUIRED))]);r=generate_guarded(c,self.messages,'event',self.out);self.assertEqual(r.cloud_attempts[0]['failure'],'missing_event_sections')
 def test_empty_and_transport(self):
  c=Client([Stream(''),Stream('A runner walks.',error=True)])
  with self.assertRaises(ValueError):generate_guarded(c,self.messages,'clip',self.out)
  self.assertEqual(len(c.calls),2);self.assertTrue(all(s.closed for s in c.streams))
 def test_distinct_actions(self):self.assertFalse(repetition_info(' '.join(f'A runner crosses marker {i}.' for i in range(100)))['detected'])
 def test_alternating_loop(self):self.assertTrue(repetition_info('The blue runner walks. The white runner walks. '*30)['detected'])
if __name__=='__main__':unittest.main()
