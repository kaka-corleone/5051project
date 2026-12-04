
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
from types import SimpleNamespace
from cfd_long_video_test import RoutedClient,score
class SuiteTests(unittest.TestCase):
 def test_route_images_stays_local(self):
  seen=[]
  def text(**kw):seen.append(('cloud',kw));return 'text'
  def image(**kw):seen.append(('local',kw));return 'image'
  def client(f):return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=f)))
  routed=RoutedClient(client(text),'cloud-text',client(image))
  self.assertEqual(routed.chat.completions.create(model='ignored',messages=[{'role':'user','content':[{'type':'text','text':'question'}]}]),'text')
  self.assertEqual(routed.chat.completions.create(model='ignored',messages=[{'role':'user','content':[{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,LOCAL'}}]}],extra_body={'thinking':{'type':'disabled'}}),'image')
  self.assertEqual(seen[0][1]['model'],'cloud-text');self.assertEqual(seen[1][1]['model'],'qwen3-vl-8b')
  self.assertNotIn('extra_body',seen[1][1]);self.assertNotIn('image_url',str(seen[0]))
 def test_score_errors_are_incorrect(self):
  record={'answer':{'Answer':'A','Confidence':True},'error':{'type':'error'},'elapsed_seconds':2,'frames_extracted':8,'frames_submitted':16,'trace':[{'raw_output':'x'}]}
  result=score({'Q01':record},{'Q01':{'answer':'A','category':'local'}})
  self.assertEqual(result['summary']['correct'],0);self.assertEqual(result['summary']['errors'],1)
  self.assertEqual(result['summary']['frames_submitted'],16)
if __name__=='__main__':unittest.main()
