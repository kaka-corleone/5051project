"""Q15 demonstration. Final matching is deterministic; intermediate semantic extraction is local 8B."""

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

import json,time
from pathlib import Path
from openai import OpenAI
from cfd_long_video_test import ROOT,QUESTIONS,ANSWERS
from cfd_time_normalization import normalize_question_times
from cfd_sequence_adapter import prepare_sequence_inputs
from cfd_sequence_tool import run_tool
from cfd_run_monitor import RunMonitor
from cfd_caption_clips import write_json

def main():
 base=project_join(ROOT, 'outputs/throne_30min_test');out=base/('sequence_tool_demo_'+str(time.time_ns()));out.mkdir()
 write_json(base/'latest_sequence_tool_demo.json',{'output_dir':str(out),'state':'running'})
 monitor=RunMonitor(out).start();trace=[];complete=False
 try:
  question=next(q for q in json.loads(QUESTIONS.read_text()) if q['id']=='Q15')
  pointer=json.loads((base/'latest_timestamp_descriptions.json').read_text());descriptions=json.loads((Path(pointer['output_dir'])/'descriptions.json').read_text())['rows']
  _,conversions=normalize_question_times(question['question']);targets=[x['seconds'] for x in conversions]
  assert targets==[d['timestamp_seconds'] for d in descriptions]
  client=OpenAI(base_url='http://127.0.0.1:8000/v1',api_key='EMPTY',timeout=600,default_headers={'Accept-Encoding':'identity'})
  with monitor.span('semantic_adapter'):
   arguments,metadata=prepare_sequence_inputs(client,'qwen3-vl-8b',question['options'],descriptions,targets,trace)
  write_json(out/'structured_input.json',arguments);write_json(out/'semantic_metadata.json',metadata)
  with monitor.span('deterministic_match'):result=run_tool(arguments)
  write_json(out/'match_result.json',result)
  # Reference is loaded only after the tool has returned and its result has been saved.
  ref=json.loads(ANSWERS.read_text())['Q15']['answer']
  report={'question_id':'Q15','selected_option':result['selected_option'],'reference_option':ref,'letter_matches_reference':result['selected_option']==ref,'status':result['status'],'requires_verification':result['requires_verification'],'unresolved_options':result['unresolved_options'],'scope':'One diagnostic demonstration on previously generated independent descriptions. Not an end-to-end benchmark. Semantic compilation/grounding can be wrong even when quotes exist. No reference was used by adapter or matching tool.'}
  write_json(out/'report.json',report);complete=True;print('SEQUENCE_DEMO',json.dumps(report,ensure_ascii=False),flush=True)
 finally:
  write_json(out/'adapter_trace.json',trace);performance=monitor.close()
  write_json(out/'progress.json',{'state':'complete' if complete else 'error','elapsed_seconds':performance['elapsed_seconds']})
  write_json(base/'latest_sequence_tool_demo.json',{'output_dir':str(out),'state':'complete' if complete else 'error'})
if __name__=='__main__':main()
