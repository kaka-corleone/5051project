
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

import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import cfd_cloud_frame_first as experiment
from cfd_run_monitor import RunMonitor
class CloudFrameTests(unittest.TestCase):
 def test_direct_images_and_fresh_observations_only(self):
  description={k:'Visible content' for k in ['scene','people','objects','visible_action','uncertainty']}
  outputs=[description,description,description,{'Confidence':True,'Answer':'C','Time Period':[[735,1215]],'Reason':'Three observed scenes match option C.'},{'consistent':True,'Reason':'Option agrees with explanation.','disputed_times_seconds':[]}]
  calls=[]
  def create(**kwargs):
   calls.append(kwargs);return SimpleNamespace(model='deepseek-flash',usage=None,choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=json.dumps(outputs.pop(0))))])
  client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
  frames=[{'timestamp':t+offset,'question_anchor':t,'requested_timestamp':t+offset,'data_url':'data:image/jpeg;base64,TEST'} for t in [735,795,1215] for offset in [0,.5]]
  with tempfile.TemporaryDirectory() as tmp,patch.object(experiment,'exact_frames',return_value=frames),patch.object(RunMonitor,'_sample',return_value=[]):
   result=experiment.run(client,Path(tmp)/'run')
  self.assertEqual(result['unique_frames'],6);self.assertEqual(result['images_submitted'],12)
  self.assertEqual([sum(x.get('type')=='image_url' for x in call['messages'][1]['content']) for call in calls],[2,2,2,6,0])
  self.assertTrue(all(call['model']=='deepseek-flash' for call in calls))
  for call in calls[:3]:self.assertNotIn('Options:',str(call['messages']))
 def test_api_error_propagates_without_local_fallback(self):
  def create(**kwargs):raise RuntimeError('test API failure')
  client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
  with self.assertRaises(RuntimeError):experiment.call_json(client,'test',[{'type':'text','text':'test'}],[])
if __name__=='__main__':unittest.main()
