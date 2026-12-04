import json,time,os
from pathlib import Path
from cfd_caption_clips import write_json
root=Path("/root/autodl-tmp/CFD");base=root/"cache/throne_of_blood_30min"
began=1795966418.8741047
report={"video":str(root/"movie/samples/throne_of_blood_30min.mp4"),"started_at_unix":began,"timing_mode":"existing_run_progress_reconstruction","stages":{"segmentation":{"elapsed_seconds":None,"note":"Stage boundary not recorded before timing instrumentation"},"local_service":{"elapsed_seconds":None,"note":"Stage boundary not recorded before timing instrumentation"}}}
while True:
    status=json.loads((base/"offline_pipeline_status.json").read_text())
    experiment=Path(status.get("experiment_cache",str(base)))
    for name,directory in [("clip_memory",base/"clips_original_prompt"),("event_memory",experiment/"events_original_prompt")]:
        p=directory/"_progress.json"
        if p.exists():
            progress=json.loads(p.read_text())
            report["stages"][name]={"elapsed_seconds":progress.get("elapsed_seconds"),"state":progress.get("state"),"completed":progress.get("completed_clips"),"total":progress.get("total_clips"),"measurement":"caption_generator_progress_wall_time","snapshot_at_unix":p.stat().st_mtime}
    report.update(state=status["state"],stage=status["stage"],elapsed_seconds=time.time()-began,updated_at_unix=time.time())
    if status["state"] in ["complete","error"]:
        report["elapsed_seconds"]=status.get("elapsed_seconds",report["elapsed_seconds"])
        known=sum(x.get("elapsed_seconds") or 0 for x in report["stages"].values())
        report["unallocated_overhead_seconds"]=max(0,report["elapsed_seconds"]-known)
    write_json(base/"offline_stage_timings.json",report)
    if status["state"] in ["complete","error"]:
        write_json(experiment/"stage_timings.json",report)
        break
    time.sleep(5)
