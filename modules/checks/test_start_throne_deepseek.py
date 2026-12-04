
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

import unittest,tempfile,json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import start_throne_deepseek as starter
class StarterTests(unittest.TestCase):
 def test_key_is_only_passed_to_child_environment(self):
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);captured={}
   def create(*args,**kwargs):
    captured.update(env=dict(kwargs['env']),args=args[0]);return SimpleNamespace(pid=45678)
   ready=SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'data':[{'id':'qwen3-vl-8b'}]})
   with patch.object(starter,'ROOT',root),patch.object(starter.requests,'get',return_value=ready),patch.object(starter.subprocess,'Popen',side_effect=create):
    job=starter.launch('TEST_ONLY_NOT_REAL')
   self.assertEqual(captured['env']['DEEPSEEK_API_KEY'],'TEST_ONLY_NOT_REAL')
   self.assertNotIn('TEST_ONLY_NOT_REAL',str(captured['args']))
   for p in root.rglob('*'):
    if p.is_file():self.assertNotIn('TEST_ONLY_NOT_REAL',p.read_text())
   self.assertFalse(job['api_key_saved_to_disk'])
 def test_empty_key_rejected(self):
  with self.assertRaises(ValueError):starter.launch('   ')
if __name__=='__main__':unittest.main()
