"""Summarize a completed single-video run; does not invoke models."""
from pathlib import Path
import json,statistics
ROOT=Path('/root/autodl-tmp/CFD')
def main():
 job=json.loads((ROOT/'outputs/videomme/latest_single_job.json').read_text());out=Path(job['output_dir']);selection=json.loads((out/'selection.json').read_text())
 assert json.loads((out/'offline_status.json').read_text())['state']=='complete'
 qa_status=json.loads((out/'qa_status.json').read_text());assert qa_status['state']=='complete'
 offline=json.loads((out/'offline_monitor/performance_summary.json').read_text())
 archived=[json.loads(f.read_text()) for f in sorted(out.glob('offline_attempt_*/offline_monitor/performance_summary.json'))]
 repair=[json.loads(f.read_text()) for f in out.glob('structure_repair_monitor/performance_summary.json')]
 monitors=archived+repair+[offline]
 stages={}
 for m in monitors:
  for entry in m['by_stage']:stages[entry['stage']]=stages.get(entry['stage'],0)+entry['elapsed_seconds']
 count=sum(m['overall_gpu']['samples'] for m in monitors)
 merged_gpu={'samples':count,'gpu_util_mean_percent':sum((m['overall_gpu']['gpu_util_mean_percent'] or 0)*m['overall_gpu']['samples'] for m in monitors)/count if count else None,'gpu_util_peak_sampled_percent':max(m['overall_gpu']['gpu_util_peak_sampled_percent'] or 0 for m in monitors),'memory_peak_sampled_gib':max(m['overall_gpu']['memory_peak_sampled_gib'] or 0 for m in monitors)}
 offline_total=sum(m['elapsed_seconds'] for m in monitors)
 online=json.loads((out/'qa_monitor/performance_summary.json').read_text());evaluation=json.loads((out/'evaluation.json').read_text());index=json.loads((out/'offline_index.json').read_text());cache=Path(index['cache_dir'])
 clips=[json.loads(f.read_text()) for f in (cache/'clips_original_prompt').glob('clip_*.json')];events=[json.loads(f.read_text()) for f in (cache/'events_original_prompt').glob('event_*.json')]
 def stats(records):
  clean=[x for x in records if len(x['attempts'])==1]
  return {'total':len(records),'first_attempt_success':len(clean),'retried_records':len(records)-len(clean),'length_retry_records':sum(any(a.get('finish_reason')=='length' for a in x['attempts'][:-1]) for x in records),'structure_repaired_records':sum(bool(x.get('structure_repair')) for x in records),'extra_attempts':sum(len(x['attempts'])-1 for x in records),'first_attempt_penalties':sorted({x['attempts'][0]['repetition_penalty'] for x in records}),'final_attempt_penalty_counts':{str(p):sum(x['attempts'][-1]['repetition_penalty']==p for x in records) for p in sorted({x['attempts'][-1]['repetition_penalty'] for x in records})},'no_retry_mean_api_seconds':statistics.mean(x['api_seconds'] for x in clean) if clean else None,'largest_api_seconds':max(x['api_seconds'] for x in records)}
 report={'videoID':job['videoID'],'video_duration_seconds':max(x['end_seconds'] for x in clips),'selection':selection,'output_dir':str(out),'correct':evaluation['correct'],'tested':evaluation['tested'],'errors':evaluation['errors'],'stage_seconds':stages,'offline_seconds':offline_total,'offline_attempt_count':len(archived)+1,'structure_repair_monitor_count':len(repair),'online_seconds':online['elapsed_seconds'],'active_processing_seconds':offline_total+online['elapsed_seconds'],'wall_seconds_launch_to_qa_complete':qa_status['updated_at_unix']-job['started_at_unix'],'clips':stats(clips),'events':stats(events),'offline_gpu':merged_gpu,'online_gpu':online['overall_gpu'],'token_usage':evaluation['token_usage'],'answers':evaluation['rows'],'comparison_note':'Different video from first pilot; no same-video original-prompt baseline, so changes in timing, failure rate or score do not establish a causal prompt improvement. All generation retries remain included.'}
 (out/'single_video_summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));(ROOT/'outputs/videomme/latest_single_summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
