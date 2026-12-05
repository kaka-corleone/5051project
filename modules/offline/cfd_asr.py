"""Offline cached speech recognition. python run.py cfd_asr VIDEO --cache-dir DIR."""
from pathlib import Path
import sys
_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "project_paths.py").is_file())
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from project_paths import bootstrap
bootstrap()
import argparse
import contextlib
import hashlib
import importlib.metadata
import json
import math
import os
import subprocess
import sysconfig
import tempfile
import time
import wave

def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    temporary.replace(path)

def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024**2), b""):
            digest.update(block)
    return digest.hexdigest()

def media_info(video):
    result = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
        "stream=codec_type,start_time,duration:format=start_time,duration", "-of", "json", str(video)],
        check=True, capture_output=True, text=True)
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    visual = next((s for s in streams if s["codec_type"] == "video"), None)
    if visual is None:
        raise ValueError("ASR input must contain a video stream")
    first = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
        "-read_intervals", "%+#32", "-show_frames", "-show_entries",
        "frame=best_effort_timestamp_time", "-of", "json", str(video)], check=True, capture_output=True, text=True)
    frames = json.loads(first.stdout).get("frames", [])
    if not frames or "best_effort_timestamp_time" not in frames[0]:
        raise ValueError("Cannot establish the video timestamp origin")
    origin = float(frames[0]["best_effort_timestamp_time"])
    duration = float(visual.get("duration") or data["format"]["duration"])
    if not math.isfinite(origin) or not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid source video timestamps")
    return {"timestamp_origin": origin, "duration_seconds": duration,
            "audio_present": any(s["codec_type"] == "audio" for s in streams)}

def extract_audio(video, output, metadata):
    origin = format(metadata["timestamp_origin"], ".12g")
    duration = format(metadata["duration_seconds"], ".12g")
    # Align audio PTS to the same first video frame used by CFD segmentation.
    audio_filter = f"asetpts=PTS-({origin})/TB,aresample=16000:async=1:first_pts=0"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-copyts", "-i", str(video),
        "-map", "0:a:0", "-vn", "-af", audio_filter, "-t", duration,
        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(output)], check=True)

def decode_pcm(path):
    import numpy as np
    with wave.open(str(path), "rb") as source:
        if (source.getframerate(), source.getnchannels(), source.getsampwidth()) != (16000, 1, 2):
            raise ValueError("ASR audio must be mono PCM16 at 16kHz")
        return np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(np.float32) / 32768

def _transcribe(audio, model_path, settings, progress):
    # Lazy imports keep GPU/model dependencies out of the online and disabled paths.
    import torch
    from faster_whisper import WhisperModel
    started = time.perf_counter()
    model = WhisperModel(str(model_path), device=settings["device"], compute_type=settings["compute_type"],
                         cpu_threads=4, num_workers=1, local_files_only=True)
    load_seconds = time.perf_counter() - started
    tick = time.perf_counter()
    iterator, info = model.transcribe(audio, beam_size=settings["beam_size"], temperature=0,
        condition_on_previous_text=False, word_timestamps=True, language=None,
        language_detection_segments=5, language_detection_threshold=.7, task="transcribe",
        vad_filter=True, vad_parameters={"threshold": .5, "min_silence_duration_ms": 2000, "speech_pad_ms": 400})
    records = []
    last_report = 0.
    for segment in iterator:
        records.append({"id": len(records), "start": float(segment.start), "end": float(segment.end), "text": segment.text,
                        "avg_logprob": float(segment.avg_logprob), "no_speech_prob": float(segment.no_speech_prob),
                        "compression_ratio": float(segment.compression_ratio),
                        "words": [{"word": w.word, "start": float(w.start), "end": float(w.end), "probability": float(w.probability)}
                                  for w in segment.words or []]})
        now = time.perf_counter()
        if now - last_report >= 10:
            progress(len(records), segment.end)
            last_report = now
    return records, {"language": info.language, "language_probability": float(info.language_probability),
        "duration_after_vad": float(info.duration_after_vad), "model_load_seconds": load_seconds,
        "transcribe_seconds": time.perf_counter() - tick}

def generate_asr(video, cache_dir, model_path, device="cuda", compute_type="float16", beam_size=5):
    import fcntl
    from cfd_asr_memory import validate_transcript
    video, directory, model_path = Path(video).resolve(), Path(cache_dir).resolve(), Path(model_path).resolve()
    if not video.is_file():
        raise FileNotFoundError(video)
    directory.mkdir(parents=True, exist_ok=True)
    output, status_path = directory / "transcript.json", directory / "status.json"
    with (directory / ".asr.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("ASR generation already running for this cache") from None
        started = time.perf_counter()
        stat = video.stat()
        settings = {"device": device, "compute_type": compute_type, "beam_size": beam_size,
                    "temperature": 0, "condition_on_previous_text": False, "vad_threshold": .5,
                    "word_timestamps": True, "engine": "faster-whisper", "engine_version": importlib.metadata.version("faster-whisper")}
        model_files = {}
        for name in ["config.json", "model.bin", "tokenizer.json", "preprocessor_config.json"]:
            path = model_path / name
            if path.is_file():
                st = path.stat()
                model_files[name] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns}
        fingerprint = {"video_path": str(video), "video_sha256": file_hash(video),
                       "settings": settings, "model_path": str(model_path), "model_files": model_files,
                       "audio_alignment_version": 1}
        if output.exists():
            cached = validate_transcript(json.loads(output.read_text()))
            if cached["fingerprint"] != fingerprint:
                raise ValueError("ASR cache has different source/settings; use a new cache directory")
            if cached["video"]["mtime_ns"] != stat.st_mtime_ns:
                raise ValueError("Video metadata changed; use a new ASR cache directory")
            return {**cached, "cache_reused": True, "transcript_path": str(output)}
        write_json(status_path, {"state": "running", "phase": "audio extraction"})
        try:
            metadata = media_info(video)
            source = {"path": str(video), "sha256": fingerprint["video_sha256"], "size_bytes": stat.st_size,
                      "mtime_ns": stat.st_mtime_ns, "duration_seconds": metadata["duration_seconds"],
                      "timestamp_origin": metadata["timestamp_origin"]}
            records, stats = [], {"language": None, "transcribe_seconds": 0, "model_load_seconds": 0}
            if metadata["audio_present"]:
                with tempfile.TemporaryDirectory(prefix="audio_", dir=directory) as temporary:
                    wav = Path(temporary) / "audio.wav"
                    extract_audio(video, wav, metadata)
                    audio = decode_pcm(wav)
                    def progress(count, position):
                        write_json(status_path, {"state": "running", "phase": "transcribing",
                            "segments": count, "processed_until_seconds": position,
                            "elapsed_seconds": time.perf_counter() - started})
                    records, stats = _transcribe(audio, model_path, settings, progress)
            data = {"schema_version": 1, "state": "complete", "video": source, "fingerprint": fingerprint,
                    "audio_present": metadata["audio_present"], "segments": records, "statistics": stats,
                    "elapsed_seconds": time.perf_counter() - started, "human_verified": False}
            try:
                validate_transcript(data)
            except ValueError:
                write_json(directory / "unvalidated_transcript.json", data)
                raise
            write_json(output, data)
            write_json(status_path, {"state": "complete", "segments": len(records),
                "audio_present": metadata["audio_present"], "elapsed_seconds": data["elapsed_seconds"],
                "transcript": str(output)})
            return {**data, "cache_reused": False, "transcript_path": str(output)}
        except BaseException as exc:
            write_json(status_path, {"state": "error", "error_type": type(exc).__name__})
            raise

def ensure_asr_cache(video, cache_dir, model_path=None, device="cuda", compute_type="float16"):
    model_path = Path(model_path) if model_path else _ROOT / "models/faster-whisper-large-v3"
    env = dict(os.environ)
    libraries = [str(p) for p in (Path(sysconfig.get_paths()["purelib"]) / "nvidia").glob("*/lib") if p.is_dir()]
    env["LD_LIBRARY_PATH"] = os.pathsep.join(libraries + [env.get("LD_LIBRARY_PATH", "")])
    args = [sys.executable, "-u", str(Path(__file__).resolve()), str(video), "--cache-dir", str(cache_dir),
            "--model", str(model_path), "--device", device, "--compute-type", compute_type]
    subprocess.run(args, check=True, env=env)
    data = json.loads((Path(cache_dir) / "transcript.json").read_text())
    return {**data, "transcript_path": str((Path(cache_dir) / "transcript.json").resolve())}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video")
    parser.add_argument("--cache-dir", required=True)
    parser.add_argument("--model", default=str(_ROOT / "models/faster-whisper-large-v3"))
    parser.add_argument("--device", choices=["cuda", "cpu"], default="cuda")
    parser.add_argument("--compute-type", default="float16")
    args = parser.parse_args()
    result = generate_asr(args.video, args.cache_dir, args.model, args.device, args.compute_type)
    print("ASR_COMPLETE", json.dumps({"transcript": result["transcript_path"],
        "segments": len(result["segments"]), "cache_reused": result["cache_reused"],
        "audio_present": result["audio_present"], "statistics": result["statistics"]}), flush=True)

if __name__ == "__main__":
    main()
