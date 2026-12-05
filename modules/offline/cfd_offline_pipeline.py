"""One-command offline indexing: segmentation -> clips -> events.
All model requests go to the local 8B service; this entry point never calls DeepSeek.
"""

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

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
import requests
from cfd_caption_clips import generate as generate_clips,write_json
from cfd_caption_events import generate_events

def ensure_service(root,autostart=True,timeout=300):
    url="http://127.0.0.1:8000/v1/models"
    def ready():
        try:
            response=requests.get(url,timeout=3)
            if response.status_code==200:
                models=response.json()["data"]
                chosen=[m for m in models if m["id"]=="qwen3-vl-8b"]
                if not chosen:raise ValueError("Port 8000 serves a different model")
                if chosen[0].get("max_model_len",32768)<32768:
                    raise ValueError("Restart the local service with --max-model-len 32768 for event captions")
                return True
        except requests.RequestException:pass
        return False
    if ready():return
    s=socket.socket();s.settimeout(2);occupied=s.connect_ex(("127.0.0.1",8000))==0;s.close()
    if occupied:raise RuntimeError("Port 8000 is occupied or the service is still starting; retry later")
    if not autostart:raise RuntimeError("Local 8B is not running")
    logs=project_join(root, "outputs/services");logs.mkdir(parents=True,exist_ok=True)
    log=logs/f"offline_vllm_{time.time_ns()}.log"
    args=[str(Path(sys.executable).parent/"vllm"),"serve",str(project_join(root, "models/Qwen3-VL-8B-Instruct")),
          "--served-model-name","qwen3-vl-8b","--host","127.0.0.1","--port","8000",
          "--dtype","bfloat16","--gpu-memory-utilization","0.85","--max-model-len","32768","--max-num-seqs","1","--mm-processor-cache-gb","0"]
    with log.open("w") as output:
        process=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
    print("Starting local 8B:",log,flush=True)
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if process.poll() is not None:raise RuntimeError(f"Local service exited; see {log}")
        if ready():return
        time.sleep(2)
    raise TimeoutError(f"Local service is still starting; see {log}")

def run(video,root=str(project_root()),max_event_seconds=None,autostart=True,asr_enabled=False,asr_model=None):
    import fcntl
    root,video=Path(root).resolve(),Path(video).resolve()
    if not video.is_file():raise FileNotFoundError(video)
    base=project_join(root, "cache")/video.stem;base.mkdir(parents=True,exist_ok=True)
    with (base/".offline_pipeline.lock").open("w") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError("Another offline pipeline is running for this video")
        return _run(video,root,base,max_event_seconds,autostart,asr_enabled,asr_model)

def _run(video,root,base,max_event_seconds,autostart,asr_enabled=False,asr_model=None):
    started=time.perf_counter()
    job={"video":str(video),"state":"running","stage":"segmentation",
         "max_event_seconds":max_event_seconds,"extra_event_cap":max_event_seconds is not None}
    status=base/"offline_pipeline_status.json"
    timing_path=base/"offline_stage_timings.json"
    timings={"video":str(video),"started_at_unix":time.time(),"state":"running","stages":{}}
    active=[None,None]
    def save_timings():
        timings["elapsed_seconds"]=time.perf_counter()-started
        write_json(timing_path,timings)
    def phase(name,cache=None):
        now=time.perf_counter()
        if active[0] is not None:
            entry=timings["stages"][active[0]]
            entry.update(elapsed_seconds=now-active[1],state="complete",ended_at_unix=time.time())
            if entry.get("cache_dir"):
                directory=Path(entry["cache_dir"])
                pattern="clip_*.json" if active[0]=="clip_memory" else "event_*.json"
                after=list(directory.glob(pattern))
                old=entry.pop("_before",{})
                reused=sum(str(x) in old and x.stat().st_mtime_ns==old[str(x)] for x in after)
                entry.update(records_after=len(after),records_reused=reused,records_written=len(after)-reused)
            print("STAGE_TIME",active[0],round(entry["elapsed_seconds"],3),"seconds",flush=True)
        active[:]=[name,now]
        if name is not None:
            entry={"started_at_unix":time.time(),"state":"running"}
            if cache is not None:
                pattern="clip_*.json" if name=="clip_memory" else "event_*.json"
                before={str(x):x.stat().st_mtime_ns for x in cache.glob(pattern)}
                entry.update(cache_dir=str(cache),records_before=len(before),_before=before)
            timings["stages"][name]=entry
        save_timings()
    write_json(status,job)
    phase("segmentation")
    try:
        print("[1/4] Segmentation",flush=True)
        args=[str(project_join(root, "cfd_split_pipeline.py")),str(video),"--project-root",str(root),"--clip-seconds","30.0"]
        if max_event_seconds is not None:args+=["--max-event-seconds",str(max_event_seconds)]
        python=Path(str(transnet_python()))
        subprocess.run([str(python)]+args,check=True)
        manifest=json.loads((base/"segmentation/manifest.json").read_text())
        variant=Path(manifest["variant_dir"])
        # Keep each event configuration separate; old 23-clip memory stays intact.
        experiment=base/"experiments"/manifest["config_id"]
        experiment.mkdir(parents=True,exist_ok=True)
        import shutil
        segment_copy=experiment/"segmentation";segment_copy.mkdir(exist_ok=True)
        for name in ["manifest.json","events.json","shots.json","clip_intervals.json"]:
            shutil.copy2(variant/name,segment_copy/name)
        job.update(stage="local_service",experiment_cache=str(experiment))
        write_json(status,job)
        asr_result=None
        if asr_enabled:
            from cfd_asr import ensure_asr_cache
            job["stage"]="asr_memory";write_json(status,job)
            phase("asr_memory")
            asr_result=ensure_asr_cache(video,base/"asr",asr_model)
        print("[2/4] Local 8B service",flush=True)
        phase("local_service")
        ensure_service(root,autostart=autostart)
        job["stage"]="clip_memory";write_json(status,job)
        print("[3/4] Fine-grained Clip Memory (reuse valid cache)",flush=True)
        phase("clip_memory",base/"clips_original_prompt")
        generate_clips(video,root)
        clip_link=experiment/"clips_original_prompt"
        if not clip_link.exists():clip_link.symlink_to(base/"clips_original_prompt",target_is_directory=True)
        if clip_link.resolve()!=(base/"clips_original_prompt").resolve():
            raise ValueError("Experiment clip path points to a different cache")
        shutil.copy2(base/"clip_memory.json",experiment/"clip_memory.json")
        job["stage"]="event_memory";write_json(status,job)
        print("[4/4] Coarse Event Memory",flush=True)
        phase("event_memory",experiment/"events_original_prompt")
        generate_events(video,root,segment_copy,experiment)
        phase(None)
        timings["state"]="complete"
        save_timings()
        write_json(experiment/"stage_timings.json",timings)
        index={"video":str(video),"memory_scope":"dual_track_offline",
            "event_memory":str(experiment/"event_memory.json"),"clip_memory":str(experiment/"clip_memory.json"),
            "cache_dir":str(experiment),"segmentation":str(segment_copy),
            "event_count":len(json.loads((experiment/"event_memory.json").read_text())),
            "clip_count":len(json.loads((experiment/"clip_memory.json").read_text())),
            "max_event_seconds":max_event_seconds,"extra_event_cap":max_event_seconds is not None,
            "elapsed_seconds":time.perf_counter()-started,"stage_timings":str(experiment/"stage_timings.json")}
        if asr_result is not None:
            index["asr_transcript"]=asr_result["transcript_path"]
            index["asr_audio_present"]=asr_result["audio_present"]
        write_json(experiment/"index_manifest.json",index)
        job.update(state="complete",stage="complete",elapsed_seconds=index["elapsed_seconds"],
                   index_manifest=str(experiment/"index_manifest.json"))
        write_json(status,job)
        print("OFFLINE_INDEX_COMPLETE",json.dumps(index,ensure_ascii=False),flush=True)
        return index
    except Exception as exc:
        if active[0] is not None:
            entry=timings["stages"][active[0]]
            entry.update(state="error",elapsed_seconds=time.perf_counter()-active[1],error_type=type(exc).__name__)
            entry.pop("_before",None)
        timings["state"]="error"
        save_timings()
        job.update(state="error",error_type=type(exc).__name__,elapsed_seconds=time.perf_counter()-started)
        write_json(status,job);raise

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("video");p.add_argument("--root",default=str(project_root()))
    p.add_argument("--max-event-seconds",type=float,default=None,
                   help="Optional practical event cap, not the paper default")
    p.add_argument("--no-autostart",action="store_true")
    p.add_argument("--asr",action="store_true",help="Cache timestamped local ASR before visual captioning")
    p.add_argument("--asr-model",default=None)
    a=p.parse_args();run(a.video,a.root,a.max_event_seconds,not a.no_autostart,a.asr,a.asr_model)

