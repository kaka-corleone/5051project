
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

import unittest,tempfile,json,time
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from cfd_run_monitor import RunMonitor
class MonitorTests(unittest.TestCase):
 def test_parsing_stage_and_units(self):
  with tempfile.TemporaryDirectory() as tmp:
   m=RunMonitor(tmp);m.question_id='Q11';m.stack=['visual_answer']
   completed=SimpleNamespace(stdout='0, 75, 40960, 49140, 250\n')
   with patch('cfd_run_monitor.subprocess.run',return_value=completed):row=m._sample()[0]
   self.assertEqual(row['memory_used_mib'],40960);self.assertEqual(row['gpu_util_percent'],75)
   self.assertEqual(row['stage'],'visual_answer');self.assertEqual(row['question_id'],'Q11')
 def test_sampling_and_span_report(self):
  with tempfile.TemporaryDirectory() as tmp:
   m=RunMonitor(tmp,interval=.01)
   completed=SimpleNamespace(stdout='0, 75, 40960, 49140, 250\n')
   with patch('cfd_run_monitor.subprocess.run',return_value=completed):
    m.start();m.question_id='Q11'
    with m.span('visual_answer'):time.sleep(.035)
    report=m.close()
   self.assertEqual(report['overall_gpu']['memory_peak_sampled_gib'],40)
   self.assertEqual(report['overall_gpu']['gpu_util_peak_sampled_percent'],75)
   self.assertGreater(report['overall_gpu']['samples'],0)
   self.assertTrue((Path(tmp)/'gpu_samples.jsonl').read_text())
   self.assertGreater(report['by_stage'][0]['elapsed_seconds'],0)
 def test_error_span_preserved(self):
  with tempfile.TemporaryDirectory() as tmp:
   m=RunMonitor(tmp)
   with self.assertRaises(ValueError):
    with m.span('test'):raise ValueError('test')
   self.assertEqual(m.spans[0]['error_type'],'ValueError')
if __name__=='__main__':unittest.main()
