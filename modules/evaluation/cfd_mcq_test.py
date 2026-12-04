"""Multiple-choice tests of cached text indexes using the paper's answer prompt.
Import and initialization do not call a model; reference answers are only read by score_run().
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

import hashlib
import json
import math
import re
import time
from pathlib import Path
from cfd_pipeline import normalize_template, fill_template, parse_dictionary, validate_answer


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_json(path, value):
    path=Path(path)
    temporary=path.with_suffix(path.suffix+".tmp")
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf-8")
    temporary.replace(path)


class MCQIndexTester:
    def __init__(self, client, model, index_path, questions_path, prompt_path, output_dir,
                 max_tokens=4096, disable_thinking=True, progress=print):
        self.client,self.model=client,model
        self.index_path,self.questions_path,self.prompt_path=map(
            Path,(index_path,questions_path,prompt_path))
        self.output_dir=Path(output_dir)
        self.max_tokens,self.disable_thinking=max_tokens,disable_thinking
        self.progress=progress
        if type(max_tokens) is not int or max_tokens<1:
            raise ValueError("max_tokens must be a positive integer")
        index_source=self.index_path.read_text(encoding="utf-8")
        question_source=self.questions_path.read_text(encoding="utf-8")
        prompt_source=self.prompt_path.read_text(encoding="utf-8")
        self.memories=json.loads(index_source)
        if not isinstance(self.memories,list) or not self.memories:
            raise ValueError("The index must be a nonempty list")
        for item in self.memories:
            a,b=item["start_seconds"],item["end_seconds"]
            if any(type(t) not in (int,float) or not math.isfinite(t) for t in [a,b]) or not 0<=a<b:
                raise ValueError("Invalid index interval")
            if not isinstance(item.get("caption"),str) or not item["caption"].strip():
                raise ValueError("Missing caption")
        self.memories.sort(key=lambda item:item["start_seconds"])
        self.duration=max(item["end_seconds"] for item in self.memories)
        self.memory_text="\n\n".join(
            f"[{item['start_seconds']:.3f}, {item['end_seconds']:.3f}] seconds\n{item['caption']}"
            for item in self.memories)
        questions=json.loads(question_source)
        if not isinstance(questions,list) or not questions:
            raise ValueError("Questions must be a nonempty list")
        self.questions={}
        for item in questions:
            qid=item.get("id")
            if not isinstance(qid,str) or not re.fullmatch(r"[A-Za-z0-9_-]+",qid):
                raise ValueError("Question IDs must use letters, digits, underscores or hyphens")
            if qid in self.questions:
                raise ValueError(f"Duplicate question ID: {qid}")
            if not isinstance(item.get("question"),str) or not item["question"].strip():
                raise ValueError(f"Empty question: {qid}")
            options=item.get("options")
            if not isinstance(options,dict) or len(options)<2:
                raise ValueError(f"Question needs at least two options: {qid}")
            for letter,text in options.items():
                if not re.fullmatch(r"[A-Z]",letter) or not isinstance(text,str) or not text.strip():
                    raise ValueError(f"Invalid options: {qid}")
            # Retain only input fields; answer/reference metadata never enters a prompt.
            self.questions[qid]={"id":qid,"question":item["question"],"options":dict(options)}
        self.template=normalize_template(prompt_source)
        self.memory_placeholder="{Current Memory List (Time Period + Content Description)}"
        self.question_placeholder="{Question and Options}"
        fill_template(self.template,{self.memory_placeholder:"",self.question_placeholder:""})
        self.fingerprints={"index_sha256":sha256(index_source),
                           "questions_sha256":sha256(question_source),
                           "prompt_file_sha256":sha256(prompt_source),
                           "normalized_prompt_sha256":sha256(self.template)}
        self.last_run=None
        self.last_output=None

    def make_prompt(self, question_id):
        item=self.questions[question_id]
        question_and_options=item["question"]+"\nOptions:\n"+"\n".join(
            f"{letter}. {text}" for letter,text in item["options"].items())
        return fill_template(self.template,{
            self.memory_placeholder:self.memory_text,
            self.question_placeholder:question_and_options})

    def run(self, question_ids=None, continue_on_error=False):
        ids=list(self.questions) if question_ids is None else list(question_ids)
        if not ids or len(ids)!=len(set(ids)):
            raise ValueError("Choose at least one question, without duplicate IDs")
        unknown=[qid for qid in ids if qid not in self.questions]
        if unknown:
            raise ValueError(f"Unknown question IDs: {unknown}")
        run_dir=self.output_dir/f"run_{time.time_ns()}"
        run_dir.mkdir(parents=True,exist_ok=False)
        output=run_dir/"run.json"
        started=time.perf_counter()
        bundle={"model":self.model,"evaluation_scope":"cached_clip_text_index_only",
                "index_path":str(self.index_path),"questions_path":str(self.questions_path),
                "prompt_path":str(self.prompt_path),"prompt_source":"user_provided_paper_table_23",
                "max_tokens":self.max_tokens,"thinking_disabled":self.disable_thinking,
                "memory_count":len(self.memories),"selected_question_ids":ids,
                **self.fingerprints,"results":[],"status":"running","elapsed_seconds":0}
        self.last_run,self.last_output=bundle,output
        write_json(output,bundle)
        for position,qid in enumerate(ids,1):
            item=self.questions[qid]
            record={"id":qid,"question":item["question"],"options":item["options"],
                    "status":"running","raw_output":None,"answer":None}
            call_started=time.perf_counter()
            try:
                self.progress(f"[{position}/{len(ids)}] {qid}: {item['question']}")
                kwargs={"model":self.model,"messages":[{"role":"user","content":self.make_prompt(qid)}],
                        "max_tokens":self.max_tokens}
                if self.disable_thinking:
                    kwargs["extra_body"]={"thinking":{"type":"disabled"}}
                response=self.client.chat.completions.create(**kwargs)
                choice=response.choices[0]
                usage=getattr(response,"usage",None)
                record.update(raw_output=choice.message.content or "",
                              finish_reason=choice.finish_reason,
                              response_model=getattr(response,"model",self.model),
                              usage=usage.model_dump(mode="json") if hasattr(usage,"model_dump") else None)
                if choice.finish_reason=="length":
                    raise ValueError("Answer truncated; increase max_tokens and retry this question")
                record["answer"]=validate_answer(parse_dictionary(record["raw_output"]),
                                                  item["options"],self.duration)
                record["status"]="ok"
            except Exception as exc:
                record.update(status="error",error_type=type(exc).__name__,
                    error_message=str(exc) if isinstance(exc,(ValueError,SyntaxError))
                    else "Request/runtime failure; inspect the exception in the notebook.")
                if not continue_on_error:
                    bundle["status"]="error"
                    raise
            finally:
                record["elapsed_seconds"]=time.perf_counter()-call_started
                bundle["results"].append(record)
                bundle["elapsed_seconds"]=time.perf_counter()-started
                write_json(run_dir/f"{qid}.json",record)
                write_json(output,bundle)
        bundle["status"]="complete"
        write_json(output,bundle)
        return bundle


def score_run(run, answers_path):
    """Read references AFTER inference. No client and no API call here."""
    if isinstance(run,(str,Path)):
        run=json.loads(Path(run).read_text(encoding="utf-8"))
    reference_source=json.loads(Path(answers_path).read_text(encoding="utf-8"))
    rows=reference_source.get("answers",[]) if isinstance(reference_source,dict) else reference_source
    references={}
    for row in rows:
        if row["id"] in references:
            raise ValueError("Duplicate reference ID")
        references[row["id"]]=row
    scored=[]
    for record in run["results"]:
        qid=record["id"]
        if qid not in references:
            raise ValueError(f"Missing reference: {qid}")
        ref=references[qid]
        answer=record.get("answer") if record.get("status")=="ok" else None
        confident=answer["Confidence"] if answer else None
        letter=answer["Answer"] if answer else None
        expected=ref["index_expected_confidence"]
        video_match=bool(answer) and letter==ref["video_answer"]
        diagnostic_match=bool(answer) and (
            (confident is True and video_match) if expected else confident is False)
        scored.append({"id":qid,"status":record["status"],"model_confident":confident,
            "model_answer":letter,"video_reference_answer":ref["video_answer"],
            "index_expected_confidence":expected,"video_answer_match":video_match,
            "index_diagnostic_match":diagnostic_match,
            "seconds":record["elapsed_seconds"],
            "verified_frame_times_seconds":ref.get("verified_frame_times_seconds",[]),
            "reference_reason":ref.get("reason","")})
    n=len(scored)
    confident_rows=[r for r in scored if r["model_confident"] is True]
    unsupported=[r for r in scored if r["index_expected_confidence"] is False]
    summary={"tested":n,"errors":sum(r["status"]!="ok" for r in scored),
        "confident_answers":len(confident_rows),
        "answer_coverage":len(confident_rows)/n if n else None,
        "accuracy_on_confident_answers":sum(r["video_answer_match"] for r in confident_rows)/len(confident_rows) if confident_rows else None,
        "video_answer_hit_rate_all_questions":sum(r["video_answer_match"] for r in scored)/n if n else None,
        "index_diagnostic_accuracy":sum(r["index_diagnostic_match"] for r in scored)/n if n else None,
        "correct_abstentions_on_index_gaps":sum(r["model_confident"] is False for r in unsupported),
        "index_gap_questions":len(unsupported)}
    return {"summary":summary,"rows":scored,
        "note":"Self-authored diagnostic questions, not an official benchmark. Two current questions have video answers omitted from the text index; correct abstention counts as diagnostic success."}

