import av, io, base64, json, math, time
from pathlib import Path
from openai import OpenAI

root = Path("/root/autodl-tmp/CFD")
video_path = root / "test/test2.mp4"
cache_dir = root / "cache" / video_path.stem / "clips_original_prompt"
cache_dir.mkdir(parents=True, exist_ok=True)
clip_prompt = (root / "prompt/clip_prompt_original.txt").read_text(encoding="utf-8").strip()
assert clip_prompt, "Clip prompt is empty"
client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="EMPTY", timeout=600,
                default_headers={"Accept-Encoding": "identity"})

def save_clip(start, end, frames):
    output = cache_dir / f"clip_{start:06d}.json"
    if output.exists():
        print(f"CACHED {start}-{end:.2f}s", flush=True)
        return
    content = [{"type": "text", "text": clip_prompt}]
    for timestamp, image in frames:
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG")
        encoded = base64.b64encode(buffer.getvalue()).decode("utf-8")
        content.extend([
            {"type": "text", "text": f"Video timestamp: {timestamp:.2f} seconds"},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}},
        ])
    print(f"GENERATING {start}-{end:.2f}s frames={len(frames)}", flush=True)
    started = time.perf_counter()
    response = client.chat.completions.create(
        model="qwen3-vl-8b", messages=[{"role":"user", "content":content}],
        max_tokens=2048, temperature=0)
    if response.choices[0].finish_reason == "length":
        raise RuntimeError("Caption truncated; cache was not written")
    caption = response.choices[0].message.content
    if not caption or not caption.strip():
        raise RuntimeError("Empty caption; cache was not written")
    record = {"video": str(video_path), "start_seconds": start, "end_seconds": end,
              "frame_timestamps": [t for t, _ in frames], "caption": caption,
              "model":"Qwen3-VL-8B-Instruct", "sampling_fps":1,
              "thumbnail_max_size":[448,448], "prompt":clip_prompt,
              "api_seconds":time.perf_counter()-started}
    tmp = output.with_suffix(".tmp")
    tmp.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding="utf-8")
    tmp.replace(output)
    print(f"SAVED {output.name} {record['api_seconds']:.2f}s", flush=True)

clip_start = None
frames = []
next_second = 0
video_end = 0.0
with av.open(str(video_path)) as container:
    stream = container.streams.video[0]
    origin = float(stream.start_time * stream.time_base) if stream.start_time is not None else None
    for frame in container.decode(video=0):
        if frame.time is None:
            continue
        if origin is None:
            origin = float(frame.time)
        t = max(0.0, float(frame.time)-origin)
        step = float(frame.duration * frame.time_base) if frame.duration else (1/float(stream.average_rate) if stream.average_rate else 0)
        video_end = max(video_end,t+step)
        start = int(t//30)*30
        if clip_start is None:
            clip_start = start
        elif start != clip_start:
            if frames:
                save_clip(clip_start,clip_start+30,frames)
            clip_start = start
            frames = []
        if t >= next_second:
            image = frame.to_image().convert("RGB")
            image.thumbnail((448,448))
            frames.append((t,image))
            next_second = math.floor(t)+1
    if frames:
        save_clip(clip_start,video_end,frames)
print("CLIP_MEMORY_COMPLETE",flush=True)
