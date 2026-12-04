"""Sequential KTV/CFD benchmark runner. Keys remain in process memory/environment."""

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

import argparse, collections, csv, fcntl, hashlib, json, os, shutil
import subprocess, sys, time
from pathlib import Path

ROOT = Path(str(project_root()))
PYTHON = str(runtime_python())
BASE = project_join(ROOT, "outputs/videomme")
POINTER = BASE / "latest_batch_ktv_job.json"
LOCK = BASE / ".batch_ktv.lock"
DEFAULT_VIDEOS = ["Cb91B0wZYLE", "LCfBYE97rFk", "HP_J8x9lsUg", "5WIdIs3A9Ok", "7MFKy7DJsCY"]
TEMPLATE = BASE / "ktv_next_EuBhksmj0sQ_1796302880780050358"
LABELS = {
    "segmentation": "视频切分", "candidate_frame_extraction": "候选帧抽取",
    "dino_model_loading": "DINO加载", "dino_feature_extraction": "DINO特征",
    "ktv_clustering": "KTV聚类选帧", "local_service_check": "本地服务检查",
    "clip_memory_generation": "细粒度记忆", "event_memory_generation": "粗粒度记忆",
    "index_validation_and_export": "索引校验导出",
}
def read(path, default=None):
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).exists() else default

def write(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)

def clock_text(seconds):
    if seconds is None: return "未知"
    rounded=int(seconds+0.5)
    return f"{seconds:.2f}秒 ({rounded//60}分{rounded%60:02d}秒)"

def table(headers, rows):
    print("  ".join(headers), flush=True)
    for row in rows: print("  ".join(str(v) for v in row), flush=True)

def save_csv(path, rows):
    if not rows: return
    with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)

def code_check(manifest):
    for name, expected in manifest["source_hashes"].items():
        if hashlib.sha256((project_join(ROOT, name)).read_bytes()).hexdigest() != expected:
            raise RuntimeError("配置固定后代码发生变化，请新建批次: " + name)

def prepare(video_ids=None):
    ids = list(DEFAULT_VIDEOS if video_ids is None else video_ids)
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("视频列表不能为空或重复")
    oc = read(TEMPLATE/"config.json"); qc = read(TEMPLATE/"qa/config.json")
    hashes = {**oc["source_hashes"], **qc["source_hashes"]}
    for name in ["cfd_run_monitor.py", "cfd_token_accounting.py", Path(__file__).name]:
        hashes[name] = hashlib.sha256((project_join(ROOT, name)).read_bytes()).hexdigest()
    # A NEW batch records current relocated source hashes; old manifests remain immutable.
    hashes = {name: hashlib.sha256(project_join(ROOT, name).read_bytes()).hexdigest() for name in hashes}
    manifest = {"created_at_unix": time.time(), "template": str(TEMPLATE),
                "video_ids": ids, "source_hashes": hashes,
                "offline_config": oc, "qa_config": qc,
                "setting": "unchanged KTV + local8B + memory-first DeepSeek Flash + scope guard + isolated router",
                "api_key_saved_to_disk": False}
    code_check(manifest)
    questions = read(project_join(ROOT, "benchmarks/Video-MME/long10_questions.json"))
    for vid in ids:
        if not (project_join(ROOT, "benchmarks/Video-MME/videos")/(vid+".mp4")).is_file():
            raise FileNotFoundError(vid)
        qs = [q for q in questions if q["videoID"] == vid]
        if len(qs) != 3 or any("answer" in q for q in qs):
            raise ValueError("问题文件不合法: " + vid)
    out = BASE / ("batch_ktv_" + str(time.time_ns())); out.mkdir()
    shutil.copytree(TEMPLATE/"offline_project/prompt", out/"prompt_snapshot")
    shutil.copytree(TEMPLATE/"official_source", out/"official_source")
    manifest["snapshot_sha256"] = {
        str(f.relative_to(out)): hashlib.sha256(f.read_bytes()).hexdigest()
        for directory in ["prompt_snapshot", "official_source"]
        for f in (out/directory).rglob("*") if f.is_file()
    }
    write(out/"manifest.json", manifest)
    for vid in ids:
        folder=out/"videos"/vid;folder.mkdir(parents=True)
        write(folder/"questions.json", [q for q in questions if q["videoID"]==vid])
    write(out/"status.json", {"state":"prepared", "completed_videos":0, "total_videos":len(ids)})
    return out

def validate_snapshot(out):
    m=read(out/"manifest.json");code_check(m)
    for name,digest in m["snapshot_sha256"].items():
        if hashlib.sha256((out/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError("快照被修改: "+name)
    return m

def offline_runs(folder):
    return sorted(folder.glob("offline_*"))

def new_offline(out, folder, vid):
    m=read(out/"manifest.json");d=folder/f"offline_{len(offline_runs(folder))+1:03d}"
    d.mkdir(); iso=d/"offline_project";iso.mkdir()
    for name in ["models","tools"]:(iso/name).symlink_to(project_join(ROOT, name),target_is_directory=True)
    shutil.copytree(out/"prompt_snapshot",iso/"prompt")
    shutil.copytree(out/"official_source",d/"official_source")
    cfg=json.loads(json.dumps(m["offline_config"]))
    cfg["video"]=str(project_join(ROOT, "benchmarks/Video-MME/videos")/(vid+".mp4"))
    cfg["setting_source"]=str(out/"manifest.json")
    write(d/"config.json",cfg)
    return d

def can_resume(d,vid):
    c=d/"offline_project/cache"/vid
    if not (c/"ktv_features.npy").exists():return False
    for kind,file in [("clip","clip_intervals.json"),("event","events.json")]:
        records=read(c/"segmentation"/file)
        if records is None:return False
        if not all((c/"ktv_index"/(kind+"s_original_prompt")/f"_selection_{r[kind+'_id']:04d}.json").exists() for r in records):
            return False
    return True

def announce_stages(d,seen):
    for f in sorted(d.glob("monitor*/stage_timings.json")):
        try: spans=read(f,[])
        except ValueError: continue
        for i,s in enumerate(spans):
            identity=(str(f),i)
            if identity not in seen:
                seen.add(identity)
                print(f"  阶段结束: {LABELS.get(s['stage'],s['stage'])}  {clock_text(s['elapsed_seconds'])}" +
                      ("  失败="+s["error_type"] if s.get("error_type") else ""),flush=True)

def run_process(command, log_path, env, offline_dir=None):
    seen=set()
    # Preserve previous stage output; only announce new spans during a resume.
    if offline_dir:
        for f in offline_dir.glob("monitor*/stage_timings.json"):
            for i,_ in enumerate(read(f,[])):seen.add((str(f),i))
    with Path(log_path).open("a",encoding="utf-8") as log:
        proc=subprocess.Popen(command,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,
                              stdout=log,stderr=subprocess.STDOUT)
        write(Path(log_path).with_suffix(".process.json"),{"pid":proc.pid,"started_at_unix":time.time(),"command":command})
        while proc.poll() is None:
            if offline_dir: announce_stages(offline_dir,seen)
            time.sleep(2)
        if offline_dir: announce_stages(offline_dir,seen)
        if proc.returncode:
            raise RuntimeError(f"子进程退出码 {proc.returncode}，日志: {log_path}")

def offline(out,folder,vid):
    runs=offline_runs(folder);d=runs[-1] if runs else None;resume=False
    if d and read(d/"status.json",{}).get("state")=="complete":return d
    if d and can_resume(d,vid):resume=True
    else:
        if d:print("选帧阶段尚未完整，将保留旧目录并新建离线尝试。",flush=True)
        d=new_offline(out,folder,vid)
    command=[PYTHON,"-u",str(project_join(ROOT, "cfd_ktv_offline.py")),str(d)]
    if resume:command.append("--resume")
    env=dict(os.environ);env.pop("DEEPSEEK_API_KEY",None)
    print("离线目录:",d,"断点续跑:",resume,flush=True)
    run_process(command,d/"offline.log",env,d)
    if read(d/"status.json",{}).get("state")!="complete":raise RuntimeError("离线未完成")
    return d

def qa(out,folder,vid,index):
    question_list=read(folder/"questions.json")
    def saved_predictions():
        result={}
        for d in sorted(folder.glob("qa_*")):
            for q in question_list:
                f=d/"ktv_scope_guard"/(q["question_id"]+".json")
                if f.exists():
                    value=read(f).get("record")
                    if value:result[q["question_id"]]=value
        return result
    predictions=saved_predictions()
    missing=[q for q in question_list if q["question_id"] not in predictions]
    if missing:
        attempts=sorted(folder.glob("qa_*"))
        d=folder/f"qa_{len(attempts)+1:03d}";d.mkdir()
        cfg=json.loads(json.dumps(read(out/"manifest.json")["qa_config"]))
        cfg.update(video=str(project_join(ROOT, "benchmarks/Video-MME/videos")/(vid+".mp4")),videoID=vid,
                   indexes={"ktv_scope_guard":{"cache_dir":index}},
                   question_count=len(missing),test_purpose="Frozen-setting batch run; references loaded after predictions.")
        write(d/"config.json",cfg);write(d/"questions.json",missing)
        print(f"问答: {len(missing)}题，已保存的答题记录不重跑。",flush=True)
        run_process([PYTHON,"-u",str(project_join(ROOT, "cfd_memory_qa_compare.py")),"worker",str(d)],d/"qa.log",dict(os.environ))
        predictions=saved_predictions()
    if any(q["question_id"] not in predictions for q in question_list):
        raise RuntimeError("部分题目没有保存回答")
    # Score only after all predictions exist; references never enter model inputs.
    refs={r["question_id"]:r["answer"] for r in read(project_join(ROOT, "benchmarks/Video-MME/long10_answers.json"))}
    rows=[]
    for q in question_list:
        qid=q["question_id"];r=predictions[qid];answer=r.get("answer") or {}
        actual=answer.get("Answer","No Answer");error=r.get("error")
        rows.append({"question_id":qid,"prediction":actual,"reference":refs[qid],
            "correct":not error and actual==refs[qid],"error":error,"confidence":answer.get("Confidence"),
            "reason":answer.get("Reason"),"time_period":answer.get("Time Period"),
            "termination":r.get("termination"),"seconds":r.get("comparison_elapsed_seconds",r.get("elapsed_seconds")),
            "frames_extracted":r.get("frames_extracted",0)})
    write(folder/"combined_evaluation.json",{"rows":rows})
    return rows

def monitors(folder):
    paths=[]
    for d in offline_runs(folder):paths.extend(d.glob("monitor*/performance_summary.json"))
    for d in sorted(folder.glob("qa_*")):paths.extend(d.glob("monitor/performance_summary.json"))
    return [(f,read(f)) for f in paths]

def summarize(folder):
    stats=monitors(folder);stages=collections.defaultdict(float);gpu=[];rows={};tokens=collections.Counter()
    for f,m in stats:
        for s in m["by_stage"]:stages[s["stage"]]+=s["elapsed_seconds"]
        gpu.append(m["overall_gpu"])
    off=[m for f,m in stats if f.parent.parent.name.startswith("offline_")]
    online=[m for f,m in stats if f.parent.parent.name.startswith("qa_")]
    token_unknown=0
    for d in sorted(folder.glob("qa_*")):
        t=read(d/"ktv_scope_guard/token_usage_summary.json")
        if t:
            total=t["overall"]
            for k in ["prompt_tokens","completion_tokens","total_tokens","api_responses","images_submitted","usage_missing_responses"]:
                if isinstance(total.get(k),(int,float)):tokens[k]+=total[k]
        elif (d/"qa.log").exists():token_unknown+=1
        e=read(d/"evaluation.json")
        if e:
            for r in e["conditions"]["ktv_scope_guard"]["rows"]:rows[r["question_id"]]=r
    combined=read(folder/"combined_evaluation.json")
    if combined:rows={r["question_id"]:r for r in combined["rows"]}
    retry_rows=[];failed=[]
    for d in offline_runs(folder):
        # Cumulative file: read once per offline run, not once per resume monitor.
        attempts=read(d/"all_caption_attempts.json",[]);groups=collections.defaultdict(list)
        for a in attempts:
            groups[(a["kind"],a["id"])].append(a)
            if a.get("failure"):failed.append(a)
        for (kind,rid),values in groups.items():
            failures=[a for a in values if a.get("failure")]
            if not failures:continue
            vid=folder.name;c=d/"offline_project/cache"/vid
            records=read(c/"segmentation"/("clip_intervals.json" if kind=="clip" else "events.json"),[])
            interval=next((r for r in records if r[kind+"_id"]==rid),{})
            retry_rows.append({"offline_run":d.name,"kind":kind,"id":rid,
                "start_seconds":interval.get("start_seconds"),"end_seconds":interval.get("end_seconds"),
                "extra_requests":max(0,len(values)-1),
                "failed_seconds":sum(a["seconds"] for a in failures),
                "token_limit_failures":sum(a.get("failure")=="token_limit" for a in failures),
                "transport_failures":sum(a.get("failure")=="transport_error" for a in failures),
                "accepted":any(not a.get("failure") for a in values)})
    # Separate token-limit affected memories from transport failures.
    affected={(r["kind"],r["id"]) for r in retry_rows if r["token_limit_failures"]}
    reptime=sum(a["seconds"] for a in failed if a.get("failure")=="token_limit")
    manifest=read(folder/"video_job.json",{})
    report={"videoID":folder.name,"counts":manifest.get("counts"),"stage_seconds":dict(stages),
        "offline_seconds":sum(m["elapsed_seconds"] for m in off),
        "qa_seconds":sum(m["elapsed_seconds"] for m in online),
        "sampled_gpu_memory_peak_gib":max([g["memory_peak_sampled_gib"] for g in gpu if g.get("memory_peak_sampled_gib") is not None],default=None),
        "repetition_token_limit_memory_count":len(affected),"token_limit_failed_seconds":reptime,
        "failed_attempt_seconds":sum(a["seconds"] for a in failed),
        "additional_requests":sum(r["extra_requests"] for r in retry_rows),
        "retry_rows":retry_rows,"question_rows":list(rows.values()),"tested":len(rows),
        "correct":sum(r["correct"] for r in rows.values()),"errors":sum(bool(r.get("error")) for r in rows.values()),
        "confident_correct":sum(r["correct"] and r.get("confidence") is True for r in rows.values()),
        "uncertain_correct":sum(r["correct"] and r.get("confidence") is False for r in rows.values()),
        "online_tokens":dict(tokens),"qa_attempts_without_usage_report":token_unknown,
        "gpu_stage_metrics":[{"report":str(f),"by_stage":m["by_stage"]} for f,m in stats],
        "timing_notes":["Processing sums all saved attempt monitors, including failed attempts and retries; excludes inter-stage gaps.",
            "If a process is killed before its final monitor report, its elapsed time is unavailable here; raw GPU samples and stage_timings remain on disk.",
            "Token-limit failures are reported separately from transport failures; repeated text requires inspecting diagnostics.",
            "Retry overhead is failed-call wall time; subtracting it is an estimate, not a no-retry rerun.",
            "GPU memory is whole-device sampled GiB; cloud GPU is not observable."]}
    report["processing_seconds"]=report["offline_seconds"]+report["qa_seconds"]
    write(folder/"report.json",report)
    save_csv(folder/"retry_details.csv",retry_rows)
    save_csv(folder/"stage_times.csv",[{"stage":s,"seconds":t} for s,t in stages.items()])
    save_csv(folder/"question_results.csv",list(rows.values()))
    return report

def show_report(r):
    print("\n=== 视频完成: "+r["videoID"]+" ===",flush=True)
    table(["阶段","秒"],[(LABELS.get(k,k),f"{v:.2f}") for k,v in r["stage_seconds"].items() if k in LABELS])
    print("问答:",clock_text(r["qa_seconds"]),"处理合计:",clock_text(r["processing_seconds"]),flush=True)
    print("复读/输出上限影响记忆:",r["repetition_token_limit_memory_count"],
          "额外请求:",r["additional_requests"],"失败生成耗时:",clock_text(r["token_limit_failed_seconds"]),flush=True)
    table(["类型","片段时间(s)","额外重试","失败生成耗时(s)"],[
        (x["kind"],f'{x["start_seconds"]}–{x["end_seconds"]}',x["extra_requests"],f'{x["failed_seconds"]:.2f}') for x in r["retry_rows"]])
    print(f'命中 {r["correct"]}/{r["tested"]}，程序错误 {r["errors"]}；确定命中 {r["confident_correct"]}，不确定命中 {r["uncertain_correct"]}',flush=True)
    table(["题号","预测","参考","Confidence","结束原因"],[
        (x["question_id"],x["prediction"],x["reference"],x["confidence"],x["termination"]) for x in r["question_rows"]])
    print("在线tokens:",r["online_tokens"].get("total_tokens",0),"显存采样峰值GiB:",r["sampled_gpu_memory_peak_gib"],flush=True)

def batch_summary(out):
    reports=[read(out/"videos"/vid/"report.json") for vid in read(out/"manifest.json")["video_ids"]]
    reports=[r for r in reports if r is not None]
    summary={"completed_videos":sum(read(out/"videos"/v/"status.json",{}).get("state")=="complete" for v in read(out/"manifest.json")["video_ids"]),"reports_including_partial":len(reports),"video_ids":[r["videoID"] for r in reports],
        "tested":sum(r["tested"] for r in reports),"correct":sum(r["correct"] for r in reports),
        "errors":sum(r["errors"] for r in reports),"uncertain_correct":sum(r["uncertain_correct"] for r in reports),
        "processing_seconds":sum(r["processing_seconds"] for r in reports),
        "online_tokens":sum(r["online_tokens"].get("total_tokens",0) for r in reports)}
    write(out/"batch_summary.json",summary)
    save_csv(out/"batch_summary.csv",[{"videoID":r["videoID"],"tested":r["tested"],"correct":r["correct"],
        "errors":r["errors"],"uncertain_correct":r["uncertain_correct"],"processing_seconds":r["processing_seconds"],
        "retry_memories":r["repetition_token_limit_memory_count"],"retry_failed_seconds":r["token_limit_failed_seconds"],
        "online_tokens":r["online_tokens"].get("total_tokens",0),"gpu_peak_gib":r["sampled_gpu_memory_peak_gib"]} for r in reports])
    return summary

def worker(out):
    m=validate_snapshot(out);BASE.mkdir(exist_ok=True)
    with LOCK.open("a") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError("另一批任务正在运行，避免占用同一GPU")
        failed=[]
        for i,vid in enumerate(m["video_ids"]):
            folder=out/"videos"/vid
            if read(folder/"status.json",{}).get("state")=="complete":
                print("跳过已完成视频:",vid,flush=True);continue
            write(out/"status.json",{"state":"running","videoID":vid,"video_number":i+1,"total_videos":len(m["video_ids"])})
            print(f"\n[{i+1}/{len(m['video_ids'])}] 开始 {vid}",flush=True)
            try:
                write(folder/"status.json",{"state":"running","stage":"offline"})
                d=offline(out,folder,vid);index=read(d/"offline_index.json")
                write(folder/"video_job.json",{"offline_dir":str(d),"counts":{"clip":index["clip_count"],"event":index["event_count"]}})
                write(folder/"status.json",{"state":"running","stage":"qa"})
                qa(out,folder,vid,index["cache_dir"])
                r=summarize(folder);show_report(r)
                write(folder/"status.json",{"state":"complete"})
            except Exception as exc:
                failed.append(vid)
                write(folder/"status.json",{"state":"error","error_type":type(exc).__name__,"message":str(exc)})
                print("视频失败，保留缓存后继续下一条:",vid,str(exc),flush=True)
                try:summarize(folder)
                except Exception:pass
            batch_summary(out)
        state="complete" if all(read(out/"videos"/v/"status.json",{}).get("state")=="complete" for v in m["video_ids"]) else "complete_with_errors"
        summary=batch_summary(out);write(out/"status.json",{"state":state,"failed_videos":failed,"summary":summary})
        print("\n批次结束",json.dumps(summary,ensure_ascii=False),"输出目录",out,flush=True)

def launch(key,video_ids=None,resume=False):
    if not isinstance(key,str) or not key.strip():raise ValueError("缺少私有API Key")
    if POINTER.exists():
        old=read(POINTER);pid=old["pid"];cmd=Path("/proc")/str(pid)/"cmdline"
        if cmd.exists() and b"cfd_batch_ktv.py" in cmd.read_bytes():raise RuntimeError("批次仍在运行，无需重复启动")
    with LOCK.open("a") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError("已有批次正在运行")
    if resume:
        if not POINTER.exists():raise RuntimeError("无可恢复批次")
        out=Path(read(POINTER)["output_dir"]);validate_snapshot(out)
        for process_file in out.rglob("*.process.json"):
            info=read(process_file);cmd=Path("/proc")/str(info["pid"])/"cmdline"
            if cmd.exists() and cmd.read_bytes().rstrip(b"\\0").split(b"\\0")==[v.encode() for v in info["command"]]:
                raise RuntimeError("旧子进程仍在运行，请先等待其退出: "+str(info["pid"]))
    else:out=prepare(video_ids)
    env=dict(os.environ);env["DEEPSEEK_API_KEY"]=key
    with (out/"batch.log").open("a",encoding="utf-8") as log:
        proc=subprocess.Popen([PYTHON,"-u",str(Path(__file__).resolve()),"worker",str(out)],
            cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    job={"pid":proc.pid,"output_dir":str(out),"started_at_unix":time.time(),"api_key_saved_to_disk":False}
    write(POINTER,job);print("已启动:",json.dumps(job,ensure_ascii=False));print("查看日志: tail -f "+str(out/"batch.log"))
    return job

def status():
    j=read(POINTER)
    if not j:print("尚未启动批次");return
    out=Path(j["output_dir"]);print("目录:",out);print(json.dumps(read(out/"status.json",{}),ensure_ascii=False,indent=2))
    for vid in read(out/"manifest.json")["video_ids"]:
        folder=out/"videos"/vid;s=read(folder/"status.json",{})
        if s.get("state")=="running":
            ds=offline_runs(folder)
            if s.get("stage")=="qa":
                qs=sorted(folder.glob("qa_*"))
                progress=read(qs[-1]/"status.json",{}) if qs else s
            else:progress=read(ds[-1]/"status.json",{}) if ds else s
            print(vid,json.dumps(progress,ensure_ascii=False))
        elif s.get("state")=="complete":show_report(read(folder/"report.json"))
        else:print(vid,s.get("state","未开始"))
    return j

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["run","resume","status","worker"])
    parser.add_argument("directory",nargs="?")
    args=parser.parse_args()
    if args.action=="worker":worker(Path(args.directory))
    elif args.action=="status":status()
    else:
        import getpass
        launch(os.environ.get("DEEPSEEK_API_KEY") or getpass.getpass("DeepSeek API Key: "),resume=args.action=="resume")
