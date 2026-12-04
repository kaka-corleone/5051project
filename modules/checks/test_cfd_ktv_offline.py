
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
import numpy as np
from cfd_ktv_offline import select_window,invalid_caption,REQUIRED
class Tests(unittest.TestCase):
 def test_interval_boundaries(self):
  t=np.array([0.,1.,2.,3.]);f=np.eye(4);self.assertEqual(select_window(t,f,1.,3.,8,None),[1,2])
 def test_global_index_mapping(self):
  t=np.arange(6,dtype=float);f=np.eye(6);self.assertEqual(select_window(t,f,2.,6.,2,lambda f,k:[3,0]),[2,5])
 def test_duplicate_candidates_reduce_cluster_budget(self):
  t=np.arange(5,dtype=float);f=np.ones((5,3));calls=[]
  def select(f,k):calls.append(k);return [0]
  self.assertEqual(select_window(t,f,0,5,3,select),[0]);self.assertEqual(calls,[1])
 def test_duplicate_representatives_rejected(self):
  with self.assertRaises(ValueError):select_window(np.arange(4.),np.eye(4),0,4,2,lambda f,k:[1,1])
 def test_missing_frames_rejected(self):
  with self.assertRaises(ValueError):select_window(np.arange(4.),np.eye(4),10,20,2,None)
 def test_output_validation(self):
  self.assertEqual(invalid_caption('text','length','clip'),'token_limit');self.assertEqual(invalid_caption('text','stop','event'),'missing_event_sections');self.assertIsNone(invalid_caption('\n'.join(REQUIRED),'stop','event'));self.assertEqual(invalid_caption('','stop','clip'),'empty_caption')
if __name__=='__main__':unittest.main()
