"""Coarse Event Memory generation, using the saved original event prompt."""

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
from pathlib import Path
from cfd_caption_clips import _generate
from cfd_split_pipeline import validate_partition

def generate_events(video, root=str(project_root()), segmentation_dir=None, output_cache=None):
    import fcntl
    root,video=Path(root).resolve(),Path(video).resolve()
    base=project_join(root, "cache")/video.stem
    segmentation=Path(segmentation_dir) if segmentation_dir else base/"segmentation"
    cache=Path(output_cache) if output_cache else base
    manifest=json.loads((segmentation/"manifest.json").read_text())
    intervals=json.loads((segmentation/"events.json").read_text())
    if Path(manifest["video"]).resolve()!=video:
        raise ValueError("Segmentation belongs to another video")
    validate_partition(intervals,manifest["duration_seconds"])
    digest=hashlib.sha256()
    with video.open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):digest.update(block)
    if digest.hexdigest()!=manifest["source_sha256"]:
        raise ValueError("Source changed since segmentation")
    prompt=(project_join(root, "prompt/event_prompt_original.txt")).read_text(encoding="utf-8").strip()
    if not prompt:raise ValueError("Empty original event prompt")
    config={"memory_kind":"event","source_sha256":digest.hexdigest(),
        "prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest(),
        "model":"Qwen3-VL-8B-Instruct","served_model":"qwen3-vl-8b",
        "sampling_fps":1,"thumbnail_max_size":[448,448],"temperature":0,
        "intervals":[[e["start_seconds"],e["end_seconds"]] for e in intervals]}
    sampling_path=project_join(root, "cache")/video.stem/"caption_sampling_config.json"
    if sampling_path.exists():
        sampling=json.loads(sampling_path.read_text())
        config.update({k:sampling[k] for k in ["temperature","top_p","top_k","seed"]})
        config["sampling_profile"]=sampling.get("name","custom")
    fingerprint=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()
    cache.mkdir(parents=True,exist_ok=True)
    out=cache/"events_original_prompt";out.mkdir(parents=True,exist_ok=True)
    with (out/".caption.lock").open("w") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError("Event generation already running")
        result=_generate(video,cache,out,intervals,manifest,prompt,config,fingerprint,kind="event")
    records=json.loads((cache/"event_memory.json").read_text())
    required=["SCENE_OVERVIEW:","LOCATION_SEQUENCE:","MAIN_ENTITIES:","KEY_OBJECTS:",
              "EVENT_FLOW","STATE_CHANGES:","PROMINENT_TEXT:","ANCHOR_MOMENTS","TAGS"]
    missing={e["event_id"]:[s for s in required if s not in e["caption"]] for e in records}
    missing={key:value for key,value in missing.items() if value}
    if missing:raise ValueError(f"Event caption missing required sections: {missing}")
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("video");p.add_argument("--root",default=str(project_root()))
    p.add_argument("--segmentation-dir");p.add_argument("--output-cache")
    a=p.parse_args();generate_events(a.video,a.root,a.segmentation_dir,a.output_cache)

