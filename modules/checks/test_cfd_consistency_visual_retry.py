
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
from unittest.mock import patch
from test_cfd_pipeline import FakeClient
import cfd_consistency_visual_retry as repair
from cfd_run_monitor import RunMonitor
class ConsistencyTests(unittest.TestCase):
 def test_check_fields_and_allowed_times(self):
  with self.assertRaises(ValueError):repair.validate_check({'consistent':False,'Reason':'x','disputed_times_seconds':[985]},[735,795,1215])
  with self.assertRaises(ValueError):repair.validate_check({'consistent':'false','Reason':'x','disputed_times_seconds':[]},[735])
 def test_target_budget_and_bounds(self):
  targets=repair.targets_for([735,795,1215],1800)
  self.assertEqual(len(targets),6);self.assertEqual([t for _,t in targets],[735,735.5,795,795.5,1215,1215.5])
  with self.assertRaises(ValueError):repair.targets_for(list(range(9)),1800)
  with self.assertRaises(ValueError):repair.targets_for([-1],1800)
 def workflow(self,after=True):
  baseline=Path(json.loads((repair.ROOT/'outputs/throne_30min_test/latest_full20_summary.json').read_text())['run_dir'])
  before={'consistent':False,'Reason':'Selected option conflicts with explained sequence.','disputed_times_seconds':[1215]}
  revised={'Confidence':True,'Answer':'C','Time Period':[[735,1215]],'Reason':'Visible frames establish the scene sequence.'}
  outputs=[before,revised,{'consistent':after,'Reason':'test','disputed_times_seconds':[]},{'consistent':True,'Reason':'Option matches explanation.','disputed_times_seconds':[]}]
  client=FakeClient(outputs)
  def frames(video,anchors,duration):return [{'timestamp':t,'question_anchor':a,'requested_timestamp':t,'data_url':'data:image/jpeg;base64,TEST'} for a,t in repair.targets_for(anchors,duration)]
  with tempfile.TemporaryDirectory() as tmp:
   with patch.object(repair,'exact_frames',side_effect=frames) as extractor,patch.object(RunMonitor,'_sample',return_value=[]):
    result=repair.run(client,Path(tmp)/'result',baseline)
   self.assertEqual(extractor.call_count,1)
  self.assertEqual(result['rows'][0]['visual_retry_count'],1);self.assertEqual(result['rows'][0]['frames_submitted'],6)
  self.assertEqual(result['rows'][1]['status'],'consistent_no_retry');self.assertEqual(result['rows'][1]['frames_submitted'],0)
  self.assertEqual(len(client.requests),4)
  return result
 def test_inconsistent_candidate_triggers_one_visual_retry(self):
  result=self.workflow(True);self.assertEqual(result['rows'][0]['final_answer']['Answer'],'C')
 def test_still_inconsistent_abstains_without_second_retry(self):
  result=self.workflow(False);self.assertEqual(result['rows'][0]['final_answer']['Answer'],'No Answer')
if __name__=='__main__':unittest.main()
