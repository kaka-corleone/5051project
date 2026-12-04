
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
from cfd_time_normalization import normalize_question_times
class TimeTests(unittest.TestCase):
 def values(self,text):return [x['seconds'] for x in normalize_question_times(text)[1]]
 def test_mmss(self):self.assertEqual(self.values('At about 13:15, where?'),[795])
 def test_hhmmss(self):self.assertEqual(self.values('At 01:02:03.5'),[3723.5])
 def test_range(self):self.assertEqual(self.values('Between 28:15 and 29:15'),[1695,1755])
 def test_chinese(self):self.assertEqual(self.values('在13分15秒和1小时2分3秒'),[795,3723])
 def test_english(self):self.assertEqual(self.values('At 13 minutes 15 seconds'),[795])
 def test_no_timestamp(self):self.assertEqual(normalize_question_times('Which event came first?'),('Which event came first?',[]))
 def test_invalid_clock_and_ratio(self):self.assertEqual(self.values('12:75, 3:1, 1:65:03'),[])
 def test_seconds_and_zero(self):self.assertEqual(self.values('0:00 and 795秒'),[0,795])
 def test_no_selection(self):
  text,values=normalize_question_times('At 13:15, where is the wheel?')
  self.assertIn('795 seconds',text);self.assertTrue(text.startswith('At 13:15, where is the wheel?'))
  self.assertNotIn('event_id',text);self.assertNotIn('right',text)
if __name__=='__main__':unittest.main()
