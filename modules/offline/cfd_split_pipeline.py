"""TransNetV2 shot/event/clip indexing. No captioning or external API calls."""
from __future__ import annotations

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
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
import numpy as np

VERSION = "1.0"

def write_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)

def digest_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

def run_json(command):
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)

def probe_timestamps(video):
    """Use decoded frame timestamps, not frame_number / nominal FPS."""
    metadata = run_json(["ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=index,codec_name,width,height,avg_frame_rate",
        "-of", "json", str(video)])
    if not metadata.get("streams"):
        raise ValueError("No video stream")
    details = run_json(["ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_frames", "-show_entries",
        "frame=best_effort_timestamp_time,pkt_duration_time,duration_time",
        "-of", "json", str(video)])
    frames = details.get("frames", [])
    if len(frames) < 2:
        raise ValueError("Video must contain at least two timestamped frames")
    if any("best_effort_timestamp_time" not in frame for frame in frames):
        raise ValueError("Some frames have no usable timestamps")
    timestamps = np.asarray([float(f["best_effort_timestamp_time"]) for f in frames], dtype=np.float64)
    origin = float(timestamps[0])
    timestamps -= origin
    gaps = np.diff(timestamps)
    if not np.all(np.isfinite(timestamps)) or np.any(gaps <= 0):
        raise ValueError("Non-increasing or invalid frame timestamps; normalize the source first")
    last = frames[-1]
    tail = float(last.get("duration_time") or last.get("pkt_duration_time") or np.median(gaps))
    if not math.isfinite(tail) or tail <= 0:
        tail = float(np.median(gaps))
    duration = float(timestamps[-1] + tail)
    return timestamps, duration, dict(metadata["streams"][0], timestamp_origin=origin)

def partition_shots(raw_scenes, timestamps, duration):
    """Raw TransNet scene indices have inclusive ends and may omit transition frames.
    Partition on scene starts to give every video time to exactly one interval.
    """
    starts = sorted(set([0] + [int(pair[0]) for pair in raw_scenes]))
    if any(index < 0 or index >= len(timestamps) for index in starts):
        raise ValueError("Scene index outside decoded frame range")
    cuts = [float(timestamps[index]) for index in starts] + [float(duration)]
    shots = []
    for i, (a,b) in enumerate(zip(cuts[:-1],cuts[1:])):
        if b <= a:
            raise ValueError("Zero-length shot")
        shots.append({"shot_id":i,"start_seconds":a,"end_seconds":b,
            "duration_seconds":b-a,"start_frame":starts[i],
            "end_frame_inclusive":starts[i+1]-1 if i+1<len(starts) else len(timestamps)-1})
    return shots

def merge_events(shots, minimum=60.0, maximum=None):
    """Literal previous-segment merge; first short segment initially has no predecessor."""
    if not math.isfinite(minimum) or minimum <= 0:
        raise ValueError("minimum must be positive")
    if maximum is not None and (not math.isfinite(maximum) or maximum <= 0):
        raise ValueError("maximum must be positive")
    merged = []
    for shot in shots:
        if merged and shot["duration_seconds"] < minimum:
            merged[-1]["end_seconds"] = shot["end_seconds"]
            merged[-1]["shot_ids"].append(shot["shot_id"])
        else:
            merged.append({"start_seconds":shot["start_seconds"],
                           "end_seconds":shot["end_seconds"],"shot_ids":[shot["shot_id"]]})
    events = []
    for parent_id, event in enumerate(merged):
        start,end = event["start_seconds"],event["end_seconds"]
        count = max(1,math.ceil((end-start)/maximum)) if maximum else 1
        # Optional practical mode: divide long events evenly, explicitly non-paper.
        for part in range(count):
            a,b = start+(end-start)*part/count,start+(end-start)*(part+1)/count
            ids=[s["shot_id"] for s in shots if s["start_seconds"]<b and s["end_seconds"]>a]
            events.append({"event_id":len(events),"start_seconds":a,"end_seconds":b,
                           "duration_seconds":b-a,"shot_ids":ids,"merged_event_id":parent_id})
    return events

def uniform_clips(duration, seconds=30.0):
    if not math.isfinite(duration) or duration <= 0 or not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Duration and clip size must be positive")
    return [{"clip_id":i,"start_seconds":i*seconds,"end_seconds":min((i+1)*seconds,duration),
             "duration_seconds":min((i+1)*seconds,duration)-i*seconds}
            for i in range(math.ceil(duration/seconds))]

def validate_partition(records, duration):
    if not records or abs(records[0]["start_seconds"]) > 1e-6:
        raise ValueError("Partition does not start at zero")
    cursor = 0.0
    for record in records:
        a,b = record["start_seconds"],record["end_seconds"]
        if not math.isfinite(a) or not math.isfinite(b) or abs(a-cursor)>1e-5 or b<=a:
            raise ValueError("Partition has a gap, overlap or invalid interval")
        cursor=b
    if abs(cursor-duration)>1e-5:
        raise ValueError("Partition does not cover the full video")

def export_segments(video, records, directory, prefix):
    """Accurate re-encoded video-only cuts; no keyframe-copy approximation."""
    directory = Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    for i, record in enumerate(records):
        output=directory/f"{prefix}_{i:04d}.mp4"
        if not output.exists():
            temporary=output.with_name(output.stem+".partial.mp4")
            subprocess.run(["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y",
                "-ss",str(record["start_seconds"]),"-i",str(video),
                "-t",str(record["duration_seconds"]),"-map","0:v:0",
                "-an","-c:v","libx264","-preset","fast","-crf","20",
                "-movflags","+faststart",str(temporary)],check=True)
            temporary.replace(output)
        record["segment_path"]=str(output)
    return records

def split_video(video, project_root=str(project_root()), threshold=0.5,
                minimum_event_seconds=60.0, clip_seconds=30.0,
                max_event_seconds=None, force=False, export="none", progress=print):
    started=time.perf_counter()
    video=Path(video).resolve()
    root=Path(project_root).resolve()
    if not video.is_file():
        raise FileNotFoundError(video)
    if not math.isfinite(threshold) or not 0<=threshold<=1:
        raise ValueError("threshold must be in [0,1]")
    if export not in {"none","events","clips","both"}:
        raise ValueError("Unknown export mode")
    repo=project_join(root, "tools/TransNetV2")
    weights=repo/"inference/transnetv2-weights"
    expected=[weights/"saved_model.pb",weights/"variables/variables.index",
              weights/"variables/variables.data-00000-of-00001"]
    for path in expected:
        if not path.is_file() or path.stat().st_size<200:
            raise ValueError(f"Missing or incomplete model weight: {path}")
    out=project_join(root, "cache")/video.stem/"segmentation"
    out.mkdir(parents=True,exist_ok=True)
    progress("Computing video/model fingerprints...",flush=True)
    source_hash=digest_file(video)
    model_hash=hashlib.sha256("".join(digest_file(p) for p in expected).encode()).hexdigest()
    ffmpeg_version=subprocess.run(["ffmpeg","-version"],capture_output=True,text=True,check=True).stdout.splitlines()[0]
    signature={"video_sha256":source_hash,"video_path":str(video),
               "weights_sha256":model_hash,"ffmpeg":ffmpeg_version,"pipeline_version":VERSION}
    cache_record=out/"prediction_manifest.json"
    prediction_path=out/"predictions.npy"
    timestamp_path=out/"frame_timestamps.npy"
    cached=None
    if not force and cache_record.exists() and prediction_path.exists() and timestamp_path.exists():
        saved=json.loads(cache_record.read_text())
        if saved.get("signature")==signature:
            cached=saved
    if cached:
        progress("Reusing TransNetV2 predictions; no model inference.",flush=True)
        predictions=np.load(prediction_path)
        timestamps=np.load(timestamp_path)
        duration=cached["duration_seconds"]
        metadata=cached["video_metadata"]
    else:
        progress("Reading exact frame timestamps...",flush=True)
        timestamps,duration,metadata=probe_timestamps(video)
        progress(f"Decoding {len(timestamps)} frames to 48x27 RGB...",flush=True)
        raw=subprocess.run(["ffmpeg","-nostdin","-hide_banner","-loglevel","error",
             "-i",str(video),"-map","0:v:0","-vsync","0",
             "-vf","scale=48:27","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],
             capture_output=True,check=True).stdout
        frame_bytes=27*48*3
        if len(raw)%frame_bytes:
            raise ValueError("Incomplete decoded frame")
        frames=np.frombuffer(raw,dtype=np.uint8).reshape(-1,27,48,3)
        if len(frames)!=len(timestamps):
            raise ValueError(f"Timestamp/decode frame mismatch: {len(timestamps)} vs {len(frames)}")
        # CPU inference leaves the GPU available for local captioning.
        os.environ["CUDA_VISIBLE_DEVICES"]="-1"
        os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL","2")
        os.environ.setdefault("TF_NUM_INTRAOP_THREADS","8")
        os.environ.setdefault("TF_NUM_INTEROP_THREADS","2")
        sys.path.insert(0,str(repo/"inference"))
        from transnetv2 import TransNetV2
        progress("Running TransNetV2 on CPU...",flush=True)
        model=TransNetV2(model_dir=str(weights))
        predictions,all_predictions=model.predict_frames(frames)
        np.save(prediction_path,predictions)
        np.save(out/"all_predictions.npy",all_predictions)
        np.save(timestamp_path,timestamps)
        write_json(cache_record,{"signature":signature,"duration_seconds":duration,
                                "video_metadata":metadata})
        del frames,raw,model
    if len(predictions)!=len(timestamps) or not np.all(np.isfinite(predictions)):
        raise ValueError("Invalid prediction cache")
    # Same boundary conversion as the official predictions_to_scenes method.
    active=(predictions>threshold).astype(np.uint8)
    raw_scenes=[]
    previous,start=0,0
    for index,current in enumerate(active):
        if previous==1 and current==0: start=index
        if previous==0 and current==1 and index!=0: raw_scenes.append([start,index])
        previous=current
    if active[-1]==0: raw_scenes.append([start,len(active)-1])
    if not raw_scenes: raw_scenes=[[0,len(active)-1]]
    raw_scenes=np.asarray(raw_scenes,dtype=np.int32)
    np.save(out/"raw_scenes.npy",raw_scenes)
    np.savetxt(out/"scenes_frames.txt",raw_scenes,fmt="%d")
    shots=partition_shots(raw_scenes,timestamps,duration)
    events=merge_events(shots,minimum_event_seconds,max_event_seconds)
    clips=uniform_clips(duration,clip_seconds)
    for records in [shots,events,clips]:
        validate_partition(records,duration)
    config={"threshold":threshold,"minimum_event_seconds":minimum_event_seconds,
            "max_event_seconds":max_event_seconds,"clip_seconds":clip_seconds}
    # Keep alternate splitting configurations in separate folders, so exports and
    # interval files cannot silently overwrite another configuration.
    config_id=hashlib.sha256(json.dumps({"config":config,"video_sha256":source_hash,"weights_sha256":model_hash},sort_keys=True).encode()).hexdigest()[:12]
    variant=out/"variants"/config_id
    variant.mkdir(parents=True,exist_ok=True)
    if export in {"events","both"}:
        export_segments(video,events,variant/"event_videos","event")
    if export in {"clips","both"}:
        export_segments(video,clips,variant/"clip_videos","clip")
    for filename,records in [("shots.json",shots),("events.json",events),("clip_intervals.json",clips)]:
        write_json(variant/filename,records)
        write_json(out/filename,records)
    manifest={"video":str(video),"duration_seconds":duration,"frame_count":len(timestamps),
        "video_metadata":metadata,"config":config,"config_id":config_id,
        "merge_policy":"short_shot_into_previous; first_shot_retained",
        "paper_merge_with_extra_event_cap":max_event_seconds is not None,
        "transition_assignment":"next scene start is cut; transition gaps belong to preceding shot",
        "interval_convention":"[start,end) seconds; frame ends are inclusive in scenes_frames.txt",
        "shot_count":len(shots),"event_count":len(events),"clip_count":len(clips),
        "longest_event_seconds":max(e["duration_seconds"] for e in events),
        "source_sha256":source_hash,"weights_sha256":model_hash,
        "output_dir":str(out),"variant_dir":str(variant),
        "elapsed_seconds":time.perf_counter()-started,"used_prediction_cache":cached is not None}
    write_json(variant/"manifest.json",manifest)
    write_json(out/"manifest.json",manifest)
    progress(json.dumps({k:manifest[k] for k in [
        "duration_seconds","shot_count","event_count","clip_count",
        "longest_event_seconds","elapsed_seconds","output_dir"]},ensure_ascii=False,indent=2),flush=True)
    if manifest["event_count"]==1:
        progress("Only one merged event. Longer videos do not necessarily produce multiple events.",flush=True)
    return manifest

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video")
    parser.add_argument("--project-root",default=str(project_root()))
    parser.add_argument("--threshold",type=float,default=0.5)
    parser.add_argument("--minimum-event-seconds",type=float,default=60)
    parser.add_argument("--clip-seconds",type=float,default=30)
    parser.add_argument("--max-event-seconds",type=float,default=None,
                        help="Optional practical cap; not the paper default")
    parser.add_argument("--export",choices=["none","events","clips","both"],default="none")
    parser.add_argument("--force",action="store_true")
    args=parser.parse_args()
    split_video(**vars(args))

if __name__=="__main__":
    main()

