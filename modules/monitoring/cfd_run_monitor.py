"""Wall-time spans plus sampled whole-device GPU metrics; no model requests."""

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

import contextlib,json,subprocess,threading,time,collections
from pathlib import Path
from cfd_caption_clips import write_json
class RunMonitor:
 def __init__(self,directory,interval=1.0):
  self.directory=Path(directory);self.directory.mkdir(parents=True,exist_ok=True)
  self.interval=interval;self.origin=time.perf_counter();self.started_at=time.time()
  self.stop_event=threading.Event();self.lock=threading.Lock();self.stack=[];self.spans=[];self.samples=[];self.errors=[];self.question_id=None
 def start(self):
  self.thread=threading.Thread(target=self._worker,daemon=True);self.thread.start();return self
 @contextlib.contextmanager
 def span(self,name):
  start=time.perf_counter()-self.origin
  with self.lock:self.stack.append(name)
  error=None
  try:yield
  except BaseException as exc:error=type(exc).__name__;raise
  finally:
   end=time.perf_counter()-self.origin
   with self.lock:
    self.stack.pop();self.spans.append({'stage':name,'question_id':self.question_id,'start_seconds':start,'end_seconds':end,'elapsed_seconds':end-start,'error_type':error})
   write_json(self.directory/'stage_timings.json',self.spans)
 def _sample(self):
  result=subprocess.run(['nvidia-smi','--query-gpu=index,utilization.gpu,memory.used,memory.total,power.draw','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=4,check=True)
  offset=time.perf_counter()-self.origin
  with self.lock:stage=self.stack[-1] if self.stack else 'between_stages';qid=self.question_id
  rows=[]
  for line in result.stdout.strip().splitlines():
   fields=[x.strip() for x in line.split(',')]
   if len(fields)!=5:raise ValueError('Unexpected GPU metrics output')
   def number(x):
    try:return float(x)
    except ValueError:return None
   rows.append({'offset_seconds':offset,'unix_time':time.time(),'stage':stage,'question_id':qid,'gpu_index':int(fields[0]),'gpu_util_percent':number(fields[1]),'memory_used_mib':number(fields[2]),'memory_total_mib':number(fields[3]),'power_w':number(fields[4])})
  return rows
 def _worker(self):
  with (self.directory/'gpu_samples.jsonl').open('a') as output:
   while not self.stop_event.is_set():
    begin=time.perf_counter()
    try:
     rows=self._sample();self.samples.extend(rows)
     for row in rows:output.write(json.dumps(row)+'\n')
     output.flush()
    except Exception as exc:self.errors.append({'offset_seconds':time.perf_counter()-self.origin,'error_type':type(exc).__name__})
    self.stop_event.wait(max(0,self.interval-(time.perf_counter()-begin)))
 def close(self):
  self.stop_event.set();self.thread.join(timeout=5)
  def summary(rows):
   util=[x['gpu_util_percent'] for x in rows if x['gpu_util_percent'] is not None]
   memory=[x['memory_used_mib'] for x in rows if x['memory_used_mib'] is not None]
   return {'samples':len(rows),'gpu_util_mean_percent':sum(util)/len(util) if util else None,'gpu_util_peak_sampled_percent':max(util) if util else None,'memory_peak_sampled_gib':max(memory)/1024 if memory else None}
  groups=collections.defaultdict(list)
  for row in self.samples:groups[(row['question_id'],row['stage'],row['gpu_index'])].append(row)
  stage_stats=[]
  for stage in sorted({x['stage'] for x in self.spans if x['stage']!='question_total'}):
   spans=[x for x in self.spans if x['stage']==stage];rows=[x for x in self.samples if x['stage']==stage]
   stage_stats.append({'stage':stage,'count':len(spans),'elapsed_seconds':sum(x['elapsed_seconds'] for x in spans),'gpu':summary(rows)})
  report={'started_at_unix':self.started_at,'elapsed_seconds':time.perf_counter()-self.origin,'sample_interval_seconds':self.interval,'gpu_scope':'Whole local GPU device, including resident vLLM allocation; DeepSeek server GPU is not observable. Peaks are sampled maxima, not guaranteed instantaneous peaks. Stages shorter than the sample interval may have no samples.',
   'overall_gpu':summary(self.samples),'by_stage':stage_stats,'by_question_stage':[{'question_id':qid,'stage':stage,'gpu_index':gpu,**summary(rows)} for (qid,stage,gpu),rows in groups.items()], 'gpu_sample_errors':self.errors}
  write_json(self.directory/'performance_summary.json',report);return report
