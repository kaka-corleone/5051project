"""Generate resumable Clip Memory using only the local captioning service."""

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
import base64
import hashlib
import io
import json
import math
import time
from pathlib import Path

import av
from openai import OpenAI


def write_json(path, value):
    path=Path(path)
    temporary=path.with_suffix(path.suffix+".tmp")
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf-8")
    temporary.replace(path)


def bound_event_tags(text):
    import re
    match=re.search(r"^TAGS(?:\s*\([^\n]*\))?\s*:",text,re.MULTILINE)
    if not match:return None
    required=["SCENE_OVERVIEW:","LOCATION_SEQUENCE:","MAIN_ENTITIES:","KEY_OBJECTS:",
              "EVENT_FLOW","STATE_CHANGES:","PROMINENT_TEXT:","ANCHOR_MOMENTS"]
    if not all(key in text[:match.start()] for key in required):return None
    parts=text[match.end():].split(",")
    # Require a delimiter AFTER the 60th item, so no tag is cut mid-token.
    if len(parts)<61:return None
    tags=[part.strip() for part in parts[:60]]
    if not all(tags):return None
    return text[:match.end()]+" "+", ".join(tags)


def caption_request(client,kwargs,kind):
    if kind!="event":return client.chat.completions.create(**kwargs)
    from types import SimpleNamespace
    chunks=client.chat.completions.create(**kwargs,stream=True,stream_options={"include_usage":True})
    text="";usage=None;finish=None
    try:
        for chunk in chunks:
            if getattr(chunk,"usage",None):usage=chunk.usage
            for choice in chunk.choices:
                text+=getattr(choice.delta,"content",None) or ""
                if choice.finish_reason:finish=choice.finish_reason
            bounded=bound_event_tags(text)
            if bounded is not None:
                text=bounded;finish="tags_limit";break
    finally:
        if hasattr(chunks,"close"):chunks.close()
    if finish not in {"stop","length","tags_limit"}:raise RuntimeError("Incomplete streaming response")
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text),finish_reason=finish)],usage=usage)


def generate(video, root=str(project_root())):
    import fcntl
    root,video=Path(root).resolve(),Path(video).resolve()
    cache=project_join(root, "cache")/video.stem
    segmentation=cache/"segmentation"
    intervals=json.loads((segmentation/"clip_intervals.json").read_text())
    manifest=json.loads((segmentation/"manifest.json").read_text())
    if Path(manifest["video"]).resolve()!=video:
        raise ValueError("Segmentation belongs to a different video")
    if not video.is_file():
        raise FileNotFoundError(video)
    prompt=(project_join(root, "prompt/clip_prompt_original.txt")).read_text(encoding="utf-8").strip()
    if not prompt:
        raise ValueError("Empty original captioning prompt")
    source_hash=hashlib.sha256()
    with video.open("rb") as stream:
        for data in iter(lambda:stream.read(1024*1024),b""):
            source_hash.update(data)
    if source_hash.hexdigest()!=manifest["source_sha256"]:
        raise ValueError("Video changed after segmentation")
    config={"source_sha256":source_hash.hexdigest(),
            "prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest(),
            "model":"Qwen3-VL-8B-Instruct","served_model":"qwen3-vl-8b",
            "sampling_fps":1,"thumbnail_max_size":[448,448],
            "intervals":[[c["start_seconds"],c["end_seconds"]] for c in intervals],
            "temperature":0}
    sampling_path=project_join(root, "cache")/video.stem/"caption_sampling_config.json"
    if sampling_path.exists():
        sampling=json.loads(sampling_path.read_text())
        config.update({k:sampling[k] for k in ["temperature","top_p","top_k","seed"]})
        config["sampling_profile"]=sampling.get("name","custom")
    fingerprint=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()
    out=cache/"clips_original_prompt"
    out.mkdir(parents=True,exist_ok=True)
    with (out/".caption.lock").open("w") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("A clip-captioning job is already running for this video")
        return _generate(video,cache,out,intervals,manifest,prompt,config,fingerprint)


def _generate(video,cache,out,intervals,manifest,prompt,config,fingerprint,kind="clip"):
    started=time.perf_counter()
    if kind not in {"clip","event"}:raise ValueError("Unknown memory kind")
    paths=([out/f"event_{i:04d}.json" for i in range(len(intervals))] if kind=="event" else
           [out/f"clip_{round(c['start_seconds']):06d}.json" for c in intervals])
    existing={}
    for i,path in enumerate(paths):
        if path.exists():
            item=json.loads(path.read_text())
            if item.get("config_fingerprint")!=fingerprint:
                raise ValueError(f"Cache configuration mismatch; preserve/archive existing cache first: {path}")
            if not item.get("caption") or item["start_seconds"]!=intervals[i]["start_seconds"] or item["end_seconds"]!=intervals[i]["end_seconds"]:
                raise ValueError(f"Incomplete or mismatched cache: {path}")
            if kind=="event":
                bounded=bound_event_tags(item["caption"])
                if bounded is not None:
                    diagnostics=out/"_diagnostics";diagnostics.mkdir(exist_ok=True)
                    original=diagnostics/f"event_{i:04d}_before_tag_bound.json"
                    if not original.exists():write_json(original,item)
                    item={**item,"caption":bounded,"event_tag_bound":60,"tag_bound_source":str(original)}
                    write_json(path,item)
            existing[i]=item
    write_json(out/"_manifest.json",dict(config,config_fingerprint=fingerprint))
    progress={"total_clips":len(intervals),"completed_clips":len(existing),"state":"running",
              "video":str(video),"elapsed_seconds":0,"memory_kind":kind}
    write_json(out/"_progress.json",progress)
    pending=[i for i in range(len(intervals)) if i not in existing]
    client=OpenAI(base_url="http://127.0.0.1:8000/v1",api_key="EMPTY",timeout=600,
                  default_headers={"Accept-Encoding":"identity"})

    retry_path=out/"_retry_state.json"
    retry_state=json.loads(retry_path.read_text()) if retry_path.exists() else {}

    def save(index,frames):
        if index in existing:
            return
        clip=intervals[index]
        if not frames:
            raise ValueError(f"No sampled frames for clip {index}")
        content=[{"type":"text","text":prompt}]
        for timestamp,image in frames:
            buffer=io.BytesIO()
            image.save(buffer,format="JPEG")
            encoded=base64.b64encode(buffer.getvalue()).decode("ascii")
            content.extend([
                {"type":"text","text":f"Video timestamp: {timestamp:.2f} seconds"},
                {"type":"image_url","image_url":{"url":"data:image/jpeg;base64,"+encoded}},
            ])
        print(f"CAPTION {index+1}/{len(intervals)} "
              f"{clip['start_seconds']:.2f}-{clip['end_seconds']:.2f}s frames={len(frames)}",flush=True)
        api_started=time.perf_counter()
        attempts=[]
        policy=[(2048,1.0),(2048,1.05),(4096,1.1),(2048,1.2),(2048,1.3)]
        start_attempt=int(retry_state.get(str(index),0))
        recovered=False
        if start_attempt>=len(policy) and kind=="event":
            from types import SimpleNamespace
            for diagnostic in sorted((out/"_diagnostics").glob(f"clip_{index:04d}_attempt_*.json")):
                saved=json.loads(diagnostic.read_text())
                bounded=bound_event_tags(saved.get("raw_output") or "")
                if bounded is not None:
                    attempts.append({**saved["attempt"],"original_finish_reason":saved["attempt"]["finish_reason"],
                        "finish_reason":"tags_limit_recovered","recovered_from":str(diagnostic)})
                    response=SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=bounded),finish_reason="tags_limit_recovered")],usage=None)
                    recovered=True;break
        if start_attempt>=len(policy) and not recovered:
            raise ValueError(f"Retry budget exhausted for clip {index}; inspect diagnostics")
        for attempt_index in ([] if recovered else range(start_attempt,len(policy))):
            budget,repetition=policy[attempt_index]
            response=caption_request(client,dict(model=config["served_model"],
                messages=[{"role":"user","content":content}],max_tokens=budget,temperature=config.get("temperature",0),
                **({"top_p":config["top_p"],"seed":config["seed"]} if "top_p" in config else {}),
                extra_body={"repetition_penalty":repetition,**({"top_k":config["top_k"]} if "top_k" in config else {})}),kind)
            attempts.append({"max_tokens":budget,"repetition_penalty":repetition,"finish_reason":response.choices[0].finish_reason,
                "usage":response.usage.model_dump(mode="json") if response.usage else None})
            if response.choices[0].finish_reason!="length":
                break
            diagnostics=out/"_diagnostics"
            diagnostics.mkdir(exist_ok=True)
            write_json(diagnostics/f"clip_{index:04d}_attempt_{attempt_index}.json",
                {"clip_id":index,"attempt":attempts[-1],"raw_output":response.choices[0].message.content})
            retry_state[str(index)]=attempt_index+1
            write_json(retry_path,retry_state)
            print(f"RETRY clip={index+1} next_policy={attempt_index+1}",flush=True)
        if response.choices[0].finish_reason=="length":
            raise ValueError(f"Clip {index} output remains truncated")
        caption=response.choices[0].message.content
        if not caption or not caption.strip():
            raise ValueError(f"Clip {index} has an empty caption")
        record={**clip,"video":str(video),"frame_timestamps":[t for t,_ in frames],
                "caption":caption,"model":config["model"],"sampling_fps":1,
                "thumbnail_max_size":[448,448],"prompt":prompt,
                "config_fingerprint":fingerprint,"api_seconds":time.perf_counter()-api_started,
                "attempts":attempts,"retry_policy_start":start_attempt,
                "event_tag_bound":60 if kind=="event" else None,
                "decoding_config":{k:config[k] for k in ["temperature","top_p","top_k","seed","sampling_profile"] if k in config}}
        write_json(paths[index],record)
        existing[index]=record
        progress.update(completed_clips=len(existing),elapsed_seconds=time.perf_counter()-started)
        write_json(out/"_progress.json",progress)
        print(f"SAVED {paths[index].name} api={record['api_seconds']:.2f}s",flush=True)

    try:
        if pending:
            current=pending[0]
            samples=[]
            next_time=intervals[current]["start_seconds"]
            with av.open(str(video)) as container:
                stream=container.streams.video[0]
                stream.thread_type="AUTO"
                origin=float(manifest["video_metadata"]["timestamp_origin"])
                if current:
                    seek_time=int((next_time+origin)/float(stream.time_base))
                    container.seek(seek_time,stream=stream,backward=True,any_frame=False)
                for frame in container.decode(video=0):
                    if frame.time is None:
                        continue
                    timestamp=float(frame.time)-origin
                    if timestamp<intervals[current]["start_seconds"]:
                        continue
                    while current<len(intervals) and timestamp>=intervals[current]["end_seconds"]:
                        save(current,samples)
                        current+=1
                        samples=[]
                        if current<len(intervals):
                            next_time=intervals[current]["start_seconds"]
                    if current>=len(intervals):
                        break
                    if current in existing or timestamp<next_time:
                        continue
                    image=frame.to_image().convert("RGB")
                    image.thumbnail(tuple(config["thumbnail_max_size"]))
                    samples.append((timestamp,image))
                    next_time=intervals[current]["start_seconds"]+math.floor(
                        timestamp-intervals[current]["start_seconds"])+1
                if current<len(intervals):
                    save(current,samples)
                    if current!=len(intervals)-1:
                        raise ValueError("Video ended before all interval boundaries")
        if len(existing)!=len(intervals):
            raise ValueError("Not all clips were captioned")
        combined=[existing[i] for i in range(len(intervals))]
        write_json(cache/("event_memory.json" if kind=="event" else "clip_memory.json"),combined)
        progress.update(state="complete",elapsed_seconds=time.perf_counter()-started)
        write_json(out/"_progress.json",progress)
        print("EVENT_MEMORY_COMPLETE" if kind=="event" else "CLIP_MEMORY_COMPLETE",json.dumps(progress),flush=True)
        return progress
    except Exception as exc:
        progress.update(state="error",error_type=type(exc).__name__,
                        elapsed_seconds=time.perf_counter()-started)
        write_json(out/"_progress.json",progress)
        raise


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video")
    parser.add_argument("--root",default=str(project_root()))
    args=parser.parse_args()
    generate(args.video,args.root)

