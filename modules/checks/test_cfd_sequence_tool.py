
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

import unittest,copy
from cfd_sequence_tool import match_sequence,run_tool

def fact(value=True):return {'value':value,'evidence':'observed fact' if value is not None else ''}
def step(name,value=True):return {'all_of':[{'fact':name,'value':value}]}
class SequenceTests(unittest.TestCase):
 def test_unique_match(self):
  x=match_sequence([{'timestamp_seconds':1,'facts':{'open':fact(True)}},{'timestamp_seconds':2,'facts':{'open':fact(False)}}],{'A':[step('open'),step('open',False)],'B':[step('open',False),step('open')]})
  self.assertEqual(x['selected_option'],'A');self.assertFalse(x['requires_verification'])
 def test_missing_is_unknown_not_absent(self):
  x=match_sequence([{'timestamp_seconds':1,'facts':{}}],{'A':[step('train',False)]})
  self.assertEqual(x['status'],'insufficient_evidence');self.assertIsNone(x['selected_option'])
 def test_null_is_unknown(self):
  x=match_sequence([{'timestamp_seconds':1,'facts':{'x':fact(None)}}],{'A':[step('x')]})
  self.assertEqual(x['options']['A']['status'],'unknown')
 def test_multiple_supported_is_ambiguous(self):
  x=match_sequence([{'timestamp_seconds':1,'facts':{'x':fact()}}],{'A':[step('x')],'B':[step('x')]})
  self.assertEqual(x['status'],'ambiguous');self.assertIsNone(x['selected_option'])
 def test_unknown_alternative_requires_review(self):
  x=match_sequence([{'timestamp_seconds':1,'facts':{'x':fact()}}],{'A':[step('x')],'B':[step('y')]})
  self.assertEqual(x['selected_option'],'A');self.assertTrue(x['requires_verification'])
 def test_all_conflict(self):
  x=match_sequence([{'timestamp_seconds':1,'facts':{'x':fact(False)}}],{'A':[step('x')]})
  self.assertEqual(x['status'],'no_match')
 def test_distant_frame_cannot_support_target(self):
  x=match_sequence([{'timestamp_seconds':985,'facts':{'x':fact()}}],{'A':[step('x')]},[795])
  self.assertEqual(x['status'],'insufficient_evidence')
 def test_explicit_requested_order_is_preserved(self):
  x=match_sequence([{'timestamp_seconds':1,'facts':{'x':fact(True)}},{'timestamp_seconds':2,'facts':{'x':fact(False)}}],{'A':[step('x',False),step('x')]},[2,1],0)
  self.assertEqual(x['selected_option'],'A')
 def test_input_not_mutated(self):
  obs=[{'timestamp_seconds':1,'facts':{'x':fact()}}];old=copy.deepcopy(obs)
  match_sequence(obs,{'A':[step('x')]});self.assertEqual(obs,old)
 def test_tied_observations_are_unknown(self):
  x=match_sequence([{'timestamp_seconds':.5,'facts':{'x':fact()}},{'timestamp_seconds':1.5,'facts':{'x':fact(False)}}],{'A':[step('x')]},[1])
  self.assertEqual(x['options']['A']['steps'][0]['alignment'],'ambiguous')
 def test_invalid_input(self):
  bad=[([{'timestamp_seconds':True,'facts':{}}],{'A':[step('x')]}),([{'timestamp_seconds':float('nan'),'facts':{}}],{'A':[step('x')]}),([{'timestamp_seconds':1,'facts':{'x':{'value':True}}}],{'A':[step('x')]}),([{'timestamp_seconds':1,'facts':{}}],{'A':[]})]
  for obs,options in bad:
   with self.subTest(obs=obs),self.assertRaises(ValueError):match_sequence(obs,options)
 def test_contradictory_requirements_rejected(self):
  with self.assertRaises(ValueError):match_sequence([{'timestamp_seconds':1,'facts':{}}],{'A':[{'all_of':[{'fact':'x','value':True},{'fact':'x','value':False}]}]})
if __name__=='__main__':unittest.main()
