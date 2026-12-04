"""One visual-verification round for uncertain multiple-choice index answers."""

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

import base64
import hashlib
import io
import json
import math
import re
import time
from pathlib import Path
from collections import deque

from cfd_pipeline import parse_dictionary, validate_answer, fill_template, normalize_template, ROUTER_DEFAULT
from cfd_mcq_test import write_json


VISUAL_ROUTER_GUIDANCE = """Visual-access clarification:
- A cached caption is incomplete. An omitted subtitle, label or attribute does not imply that the pixels lack it.
- Burned-in subtitles are readable pixels. No separate subtitle file is required to inspect them.
- When a question explicitly asks what a subtitle or visible text says, a few well-timed frames are relevant: choose YES unless there is concrete evidence that the requested text cannot be visible.
- A spoken comment can also be recovered visually when the video has on-screen subtitles. A precise timestamp plus observed on-screen text makes visual verification useful even when the selected caption omitted the comment.
- The frame plan includes explicit question timestamps. Do not reject precise subtitle retrieval on the assumption that only arbitrary sparse frames are available.
- Use NO for genuinely broad temporal reasoning or evidence known to exist only in audio or outside the video. If uncertainty concerns whether a local visual detail is present, inspect it rather than treating the caption omission as proof of absence.
These rules do not supply the answer; they decide whether to inspect pixels."""


def question_times(text):
    points=[]
    for match in re.finditer(r"(\d+)\s*分(?:\s*(\d+)\s*秒)?",text):
        points.append(float(int(match[1])*60+int(match[2] or 0)))
    for match in re.finditer(r"(?<!\d)(\d{1,3})[:：](\d{2})(?!\d)",text):
        if int(match[2])>=60:
            raise ValueError("Invalid seconds in question timestamp")
        points.append(float(int(match[1])*60+int(match[2])))
    return sorted(set(points))


def plan_frames(memories, points, fps=.1, maximum=8):
    if not memories or maximum<1 or fps<=0:
        raise ValueError("Invalid frame plan")
    start=min(c["start_seconds"] for c in memories)
    end=max(c["end_seconds"] for c in memories)
    anchors=sorted(set(t for t in points if start<=t<end))
    if len(anchors)>maximum:
        raise ValueError("Too many explicit time anchors")
    ideal=max(1,math.ceil((end-start)*fps))
    uniform=([start+i/fps for i in range(ideal)] if ideal<=maximum else
             [start+(end-start)*i/maximum for i in range(maximum)])
    remaining=[t for t in uniform if all(abs(t-a)>.01 for a in anchors)]
    slots=maximum-len(anchors)
    if len(remaining)>slots:
        if slots==1:
            remaining=[remaining[len(remaining)//2]]
        elif slots:
            remaining=[remaining[round(i*(len(remaining)-1)/(slots-1))] for i in range(slots)]
        else:
            remaining=[]
    return sorted(anchors+remaining)


def read_frames(video, targets, directory, origin=None):
    import av
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    frames=[]
    with av.open(str(video)) as container:
        stream=container.streams.video[0]
        stream.thread_type="AUTO"
        origin=(float(stream.start_time*stream.time_base) if stream.start_time is not None else 0) if origin is None else origin
        container.seek(int((targets[0]+origin)/float(stream.time_base)),stream=stream,backward=True,any_frame=False)
        index=0
        for frame in container.decode(video=0):
            if frame.time is None:
                continue
            timestamp=float(frame.time)-origin
            if timestamp<targets[index]:
                continue
            image=frame.to_image().convert("RGB")
            buffer=io.BytesIO();image.save(buffer,format="JPEG",quality=92)
            data=buffer.getvalue()
            path=directory/f"frame_{timestamp:09.3f}.jpg";path.write_bytes(data)
            frames.append({"timestamp":timestamp,"requested_timestamp":targets[index],
                           "width":image.width,"height":image.height,"path":str(path),
                           "data_url":"data:image/jpeg;base64,"+base64.b64encode(data).decode("ascii")})
            while index<len(targets) and targets[index]<=timestamp:
                index+=1
            if index>=len(targets):
                break
    if len(frames)!=len(targets):
        raise ValueError("Could not extract every requested frame")
    return frames


def _call(tester, role, prompt, trace, frames=()):
    content=[]
    if frames:
        content.append({"type":"text","text":
            "These timestamped frames are additional direct video evidence. "
            "Use visible details and text in the images together with the indexed descriptions."})
        for frame in frames:
            content.extend([
                {"type":"text","text":f"Video timestamp: {frame['timestamp']:.3f} seconds"},
                {"type":"image_url","image_url":{"url":frame["data_url"]}},
            ])
    content.append({"type":"text","text":prompt})
    kwargs={"model":tester.model,"messages":[{"role":"user","content":content}],"max_tokens":tester.max_tokens}
    if tester.disable_thinking:
        kwargs["extra_body"]={"thinking":{"type":"disabled"}}
    started=time.perf_counter()
    response=tester.client.chat.completions.create(**kwargs)
    choice=response.choices[0]
    usage=getattr(response,"usage",None)
    trace.append({"role":role,"seconds":time.perf_counter()-started,
                  "raw_output":choice.message.content or "","finish_reason":choice.finish_reason,
                  "frame_timestamps":[f["timestamp"] for f in frames],
                  "response_model":getattr(response,"model",tester.model),
                  "usage":usage.model_dump(mode="json") if hasattr(usage,"model_dump") else None})
    if choice.finish_reason=="length":
        raise ValueError(f"{role} output was truncated")
    return parse_dictionary(choice.message.content or "")


def retry_visual(tester, baseline_run, video_path, question_ids=None, max_frames=8,
                 router_prompt_path=None, frame_reader=read_frames):
    if type(max_frames) is not int or not 1<=max_frames<=8:
        raise ValueError("max_frames must be an integer from 1 to 8")
    baseline=json.loads(Path(baseline_run).read_text()) if isinstance(baseline_run,(str,Path)) else baseline_run
    for key,value in tester.fingerprints.items():
        if baseline.get(key)!=value:
            raise ValueError(f"Baseline inputs differ from current inputs: {key}")
    video=Path(video_path).resolve()
    if not video.is_file():
        raise FileNotFoundError(video)
    for item in tester.memories:
        if item.get("video") and Path(item["video"]).resolve()!=video:
            raise ValueError("Index belongs to another video")
    by_id={r["id"]:r for r in baseline["results"]}
    ids=([qid for qid,r in by_id.items() if r["status"]=="ok" and not r["answer"]["Confidence"]]
         if question_ids is None else list(question_ids))
    if not ids or len(ids)!=len(set(ids)):
        raise ValueError("Choose uncertain questions without duplicate IDs")
    for qid in ids:
        if qid not in by_id or qid not in tester.questions:
            raise ValueError(f"Missing baseline question: {qid}")
        if by_id[qid]["status"]!="ok" or by_id[qid]["answer"]["Confidence"]:
            raise ValueError(f"{qid} is not an uncertain baseline answer")
    folder=tester.output_dir/f"visual_{time.time_ns()}";folder.mkdir(parents=True,exist_ok=False)
    output=folder/"visual_run.json"
    bundle={"model":tester.model,"video":str(video),"baseline_selected_ids":ids,
            "scope":"one_visual_round_for_uncertain_clip_index_answers",
            "sampling_strategy":"0.1fps_plus_explicit_question_time_anchors",
            "max_frames_per_question":max_frames,"working_memory_capacity":16,
            "answer_prompt":"original_table23_body_with_visual_evidence_wrapper",
            "results":[],"status":"running",**tester.fingerprints}
    write_json(output,bundle)
    tester.last_visual_output=output;tester.last_visual_run=bundle
    prompt_path=Path(router_prompt_path) if router_prompt_path else tester.prompt_path.parent/"router_prompt_original.txt"
    origin=None
    segmentation=tester.index_path.parent/"segmentation/manifest.json"
    if segmentation.exists():
        origin=json.loads(segmentation.read_text()).get("video_metadata",{}).get("timestamp_origin")
    for qid in ids:
        row={"id":qid,"baseline_answer":by_id[qid]["answer"],"visual_answer":None,
             "trace":[],"frames":[],"status":"running"}
        started=time.perf_counter()
        try:
            tester.progress(f"{qid}: locating visual evidence")
            item=tester.questions[qid]
            points=question_times(item["question"])
            if points:
                if any(t<0 or t>=tester.duration for t in points):
                    raise ValueError("Question timestamp outside video")
                if len(points)==2 and re.search(r"至|到|[-–—]",item["question"]):
                    selected=[c for c in tester.memories if c["start_seconds"]<points[-1] and c["end_seconds"]>points[0]]
                else:
                    selected=[c for c in tester.memories if any(c["start_seconds"]<=t<c["end_seconds"] for t in points)]
                row["localization_method"]="question_timestamp"
            else:
                candidates=[{"clip_id":c.get("clip_id",i),"start_seconds":c["start_seconds"],
                             "end_seconds":c["end_seconds"],"caption":c["caption"]}
                            for i,c in enumerate(tester.memories)]
                prompt=("Select one clip most likely to resolve the missing visual evidence. "
                        "Return JSON with clip_id (one listed integer) and Reason. Do not answer the question.\n"
                        +json.dumps({"question":item["question"],"options":item["options"],
                                     "failure_reason":row["baseline_answer"]["Reason"],"candidates":candidates},ensure_ascii=False))
                located=_call(tester,"visual_localization",prompt,row["trace"])
                if type(located.get("clip_id")) is not int:
                    raise ValueError("Localization requires an integer clip_id")
                selected=[c for i,c in enumerate(tester.memories) if c.get("clip_id",i)==located["clip_id"]]
                if len(selected)!=1:
                    raise ValueError("Invalid localized clip")
                row["localization_method"]="model_selected_clip"
            if not selected:
                raise ValueError("No indexed interval overlaps the question time")
            row["selected_intervals"]=[[c["start_seconds"],c["end_seconds"]] for c in selected]
            row["question_time_anchors"]=points
            question_text=item["question"]+"\nOptions:\n"+"\n".join(f"{k}. {v}" for k,v in item["options"].items())
            event_text="\n".join(f"[{c['start_seconds']}, {c['end_seconds']}] {c['caption']}" for c in selected)
            if prompt_path.exists():
                router_prompt=fill_template(normalize_template(prompt_path.read_text()),{
                    "{start}":min(c["start_seconds"] for c in selected),"{end}":max(c["end_seconds"] for c in selected),
                    "{Event Memory}":event_text,"{Reason}":row["baseline_answer"]["Reason"],
                    tester.question_placeholder:question_text})
                row["router_prompt_source"]="user_provided_original"
            else:
                router_prompt=fill_template(ROUTER_DEFAULT,{"{question}":question_text,
                    "{event}":event_text,"{failure_reason}":row["baseline_answer"]["Reason"]})
                row["router_prompt_source"]="implementation_paraphrase"
            text_observed = any(re.search(
                r"text on (?:the )?screen|text appears|subtitles?|字幕",
                c["caption"], re.IGNORECASE) for c in tester.memories)
            row["router_evidence_context"] = {
                "caption_is_exhaustive": False,
                "on_screen_text_observed_in_index": text_observed,
                "exact_question_timestamps_available": points,
                "retrieval_includes_question_timestamps": bool(points),
                "image_input_supported_by_answerer": True,
            }
            router_prompt += "\n\n" + VISUAL_ROUTER_GUIDANCE + "\nAvailable evidence context:\n" + json.dumps(
                row["router_evidence_context"], ensure_ascii=False)
            row["router_guidance_version"] = "v2_visual_text_access"
            row["router_prompt_sha256"] = hashlib.sha256(router_prompt.encode()).hexdigest()
            route=_call(tester,"visual_need_router",router_prompt,row["trace"])
            if route.get("Answer") not in {"YES","NO"}:
                raise ValueError("Router must return YES or NO")
            row["router"]=route
            if route["Answer"]=="NO":
                row["status"]="router_declined"
            else:
                targets=plan_frames(selected,points,maximum=max_frames)
                tester.progress(f"{qid}: extracting {len(targets)} frames")
                frames=frame_reader(video,targets,folder/"frames"/qid,origin=origin)
                if len(frames)>max_frames or len(frames)>16:
                    raise ValueError("Visual frame budget exceeded")
                working_memory=deque(frames,maxlen=16)
                row["frames"]=[{k:v for k,v in frame.items() if k!="data_url"} for frame in working_memory]
                tester.progress(f"{qid}: multimodal re-answer")
                parsed=_call(tester,"visual_answer",tester.make_prompt(qid),row["trace"],list(working_memory))
                row["visual_answer"]=validate_answer(parsed,item["options"],tester.duration)
                row["status"]="complete"
        except Exception as exc:
            row.update(status="error",error_type=type(exc).__name__,
                       error_message=str(exc) if isinstance(exc,(ValueError,SyntaxError))
                       else "Request/runtime failure; inspect the exception locally.")
            bundle["status"]="error"
            raise
        finally:
            row["elapsed_seconds"]=time.perf_counter()-started
            bundle["results"].append(row)
            write_json(folder/f"{qid}.json",row)
            write_json(output,bundle)
    bundle["status"]="complete";write_json(output,bundle)
    return bundle


def compare_visual(baseline_run, visual_run, answers_path):
    baseline=json.loads(Path(baseline_run).read_text()) if isinstance(baseline_run,(str,Path)) else baseline_run
    visual=json.loads(Path(visual_run).read_text()) if isinstance(visual_run,(str,Path)) else visual_run
    refs=json.loads(Path(answers_path).read_text())
    refs={r["id"]:r for r in (refs["answers"] if isinstance(refs,dict) else refs)}
    after={r["id"]:r.get("visual_answer") or r["baseline_answer"] for r in visual["results"]}
    rows=[]
    for old in baseline["results"]:
        qid=old["id"];before=old.get("answer")
        final=after.get(qid,before)
        gold=refs[qid]["video_answer"]
        rows.append({"id":qid,"before":before,"after":final,"video_reference_answer":gold,
                     "before_correct":bool(before) and before["Answer"]==gold,
                     "after_correct":bool(final) and final["Answer"]==gold})
    return {"rows":rows,"summary":{"tested":len(rows),
        "before_video_answer_hits":sum(r["before_correct"] for r in rows),
        "after_video_answer_hits":sum(r["after_correct"] for r in rows),
        "visually_retried_questions":len(visual["results"]),
        "frames_submitted":sum(len(r["frames"]) for r in visual["results"])},
        "note":"Visual verification changes available evidence. Use video-answer hits, not text-only abstention labels, to assess the augmented run."}

