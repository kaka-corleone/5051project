"""Read-only live progress for cfd_batch_ktv; does not alter frozen run settings."""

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

import json,re,time
from pathlib import Path
ROOT=Path(str(project_root()))
POINTER=project_join(ROOT, "outputs/videomme/latest_batch_ktv_job.json")
LABELS={"segmentation":"视频切分","candidate_frame_extraction":"候选帧抽取",
"dino_features":"DINO特征提取","dino_model_loading":"DINO模型加载",
"ktv_selection":"KTV选帧","clip_memory":"细粒度记忆","event_memory":"粗粒度记忆",
"validate_index":"索引校验","complete":"完成","local_service":"本地服务检查"}

def read(path,default=None):
    try:return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError,ValueError):return default

def tail(path,n=10000):
    try:
        with Path(path).open("rb") as stream:
            stream.seek(max(0,Path(path).stat().st_size-n))
            return stream.read().decode("utf-8",errors="replace")
    except OSError:return ""

def duration(seconds):
    seconds=max(0,int(seconds or 0))
    return f"{seconds//60}分{seconds%60:02d}秒"

def alive(pid):
    try:
        stat=Path("/proc")/str(pid)/"stat"
        state=stat.read_text().rsplit(")",1)[1].split()[0]
        return state!="Z"
    except (OSError,IndexError):return False

def collect():
    job=read(POINTER)
    if not job:return {"state":"not_started"}
    out=Path(job["output_dir"]);manifest=read(out/"manifest.json",{})
    batch=read(out/"status.json",{});now=time.time();videos=[]
    for vid in manifest.get("video_ids",[]):
        folder=out/"videos"/vid;vs=read(folder/"status.json",{})
        entry={"videoID":vid,"state":vs.get("state","not_started")}
        r=read(folder/"report.json")
        if r:entry["result"]={k:r.get(k) for k in ["tested","correct","errors","processing_seconds"]}
        if vs.get("state")=="running":
            isqa=vs.get("stage")=="qa"
            runs=sorted(folder.glob("qa_*" if isqa else "offline_*"))
            if runs:
                d=runs[-1];s=read(d/"status.json",{});entry["progress"]=s
                log=d/("qa.log" if isqa else "offline.log");text=tail(log)
                lines=text.splitlines();entry["last_log"]=lines[-1] if lines else ""
                proc=read(d/("qa.process.json" if isqa else "offline.process.json"),{})
                entry["worker_alive"]=alive(proc.get("pid",-1))
                entry["current_attempt_wall_seconds"]=max(0,now-proc.get("started_at_unix",now))
                if s.get("stage")=="segmentation":
                    matches=re.findall(r"Processing video frames\s+(\d+)/(\d+)",text)
                    if matches:
                        done,total=map(int,matches[-1]);entry["segmentation_frames"]={"completed":done,"total":total,"percent":100*done/total}
                monitors=sorted(d.glob("monitor*"),key=lambda f:f.stat().st_mtime)
                if monitors:
                    gpu_lines=tail(monitors[-1]/"gpu_samples.jsonl").splitlines()
                    for line in reversed(gpu_lines):
                        try:entry["latest_gpu"]=json.loads(line);break
                        except ValueError:pass
                attempts=read(d/"all_caption_attempts.json",[])
                if attempts:
                    failed=[a for a in attempts if a.get("failure")]
                    entry["local_requests"]={"completed":len(attempts),"failed":len(failed),
                        "failed_seconds":sum(a.get("seconds",0) for a in failed)}
        videos.append(entry)
    return {"output_dir":str(out),"state":batch.get("state","unknown"),
        "batch_worker_alive":alive(job["pid"]),"wall_seconds_since_launch":max(0,now-job["started_at_unix"]),
        "videos":videos}

def status():
    s=collect()
    if s["state"]=="not_started":print("尚未启动批次");return
    print("目录:",s["output_dir"])
    print("批次状态:",s["state"],"进程:", "运行中" if s["batch_worker_alive"] else "已退出",
          "距本次启动:",duration(s["wall_seconds_since_launch"]))
    for v in s["videos"]:
        print("\n"+v["videoID"]+": "+{"running":"进行中","not_started":"未开始","complete":"已完成","error":"失败"}.get(v["state"],v["state"]))
        if "progress" in v:
            p=v["progress"];print("当前阶段:",LABELS.get(p.get("stage"),p.get("stage","问答")))
            print("当前子进程:", "运行中" if v["worker_alive"] else "已退出",
                  "本次尝试已运行:",duration(v["current_attempt_wall_seconds"]))
            f=v.get("segmentation_frames")
            if f:print(f"切分进度: {f['completed']}/{f['total']} 帧 ({f['percent']:.1f}%)")
            elif p.get("total") is not None:print("完成:",p.get("completed",0),"/",p["total"])
            if v.get("last_log"):print("最新日志:",v["last_log"])
            g=v.get("latest_gpu")
            if g:print("GPU利用率:",g.get("gpu_util_percent"),"%，显存:",
                round(g["memory_used_mib"]/1024,2) if g.get("memory_used_mib") is not None else "未知",
                "GiB，采样距今",max(0,round(time.time()-g["unix_time"])),"秒")
            r=v.get("local_requests")
            if r:print("已返回请求:",r["completed"],"失败:",r["failed"],"失败调用累计:",duration(r["failed_seconds"]))
        if v.get("result") and v["state"]=="complete":
            r=v["result"];print(f"命中 {r['correct']}/{r['tested']}，程序错误 {r['errors']}，处理耗时 {duration(r['processing_seconds'])}")

if __name__=="__main__":status()
