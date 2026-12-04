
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
from pathlib import Path
import numpy as np
from cfd_split_pipeline import merge_events, uniform_clips, validate_partition, partition_shots

def shots(durations):
    cursor=0
    result=[]
    for i,duration in enumerate(durations):
        result.append({"shot_id":i,"start_seconds":cursor,"end_seconds":cursor+duration,
                       "duration_seconds":duration})
        cursor+=duration
    return result

class SplitTests(unittest.TestCase):
    def test_previous_merge_and_first_short(self):
        result=merge_events(shots([20,70,10,80]),60)
        self.assertEqual([(e["start_seconds"],e["end_seconds"]) for e in result],
                         [(0,20),(20,100),(100,180)])
        validate_partition(result,180)

    def test_many_short_shots_may_form_one_event(self):
        result=merge_events(shots([10]*67),60)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["duration_seconds"],670)

    def test_exact_threshold_is_not_merged(self):
        self.assertEqual(len(merge_events(shots([60,60]),60)),2)

    def test_optional_maximum_covers_full_video(self):
        result=merge_events(shots([10]*67),60,120)
        self.assertEqual(len(result),6)
        self.assertTrue(all(e["duration_seconds"]<=120 for e in result))
        validate_partition(result,670)

    def test_clip_tail_and_exact_multiple(self):
        result=uniform_clips(55)
        self.assertEqual([(r["start_seconds"],r["end_seconds"]) for r in result],[(0,30),(30,55)])
        self.assertEqual(len(uniform_clips(60)),2)
        validate_partition(uniform_clips(667.456),667.456)

    def test_shots_assign_transition_gaps_and_cover_start(self):
        times=np.array([0,.04,.08,.12,.16,.2])
        result=partition_shots([[1,2],[4,5]],times,.24)
        self.assertEqual([r["start_frame"] for r in result],[0,1,4])
        self.assertEqual(result[-1]["end_frame_inclusive"],5)
        validate_partition(result,.24)

    def test_variable_frame_rate_uses_actual_timestamps(self):
        times=np.array([0,.04,.11,.2])
        result=partition_shots([[0,1],[2,3]],times,.25)
        self.assertEqual(result[1]["start_seconds"],.11)
        validate_partition(result,.25)

    def test_invalid_partitions_rejected(self):
        for records in [
            [{"start_seconds":1,"end_seconds":2}],
            [{"start_seconds":0,"end_seconds":1},{"start_seconds":2,"end_seconds":3}],
            [{"start_seconds":0,"end_seconds":0}]]:
            with self.assertRaises(ValueError):
                validate_partition(records,3)

    def test_invalid_options_rejected(self):
        for value in [0,-1,float("nan")]:
            with self.assertRaises(ValueError):
                uniform_clips(55,value)
            with self.assertRaises(ValueError):
                merge_events(shots([55]),value)

if __name__=="__main__":
    unittest.main()

