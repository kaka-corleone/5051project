"""CFD query loop. Importing this module never calls an API."""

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

import ast
import base64
import hashlib
import io
import json
import math
import re
import time
import uuid
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    max_iterations: int = 5
    frames_per_event: int = 8
    working_memory_frames: int = 16
    visual_fps: float = 0.1
    max_output_tokens: int = 4096
    max_frame_side: int | None = None
    disable_thinking: bool = True
    normalize_question_times: bool = False
    require_clip_read: bool = False
    asr_enabled: bool = False
    asr_transcript_path: str | None = None
    asr_max_characters: int = 12000
    asr_global_windows: int = 6
    localization_protocol: str = "event_id"

    def __post_init__(self):
        if self.localization_protocol not in ("event_id", "time_period"):
            raise ValueError("localization_protocol must be event_id or time_period")
        if type(self.asr_enabled) is not bool:
            raise ValueError("asr_enabled must be boolean")
        if self.asr_enabled and (not isinstance(self.asr_transcript_path, str) or not self.asr_transcript_path):
            raise ValueError("asr_transcript_path is required when ASR is enabled")
        if type(self.asr_max_characters) is not int or self.asr_max_characters < 512:
            raise ValueError("asr_max_characters must be an integer >=512")
        if type(self.asr_global_windows) is not int or self.asr_global_windows < 0:
            raise ValueError("asr_global_windows must be a nonnegative integer")
        if type(self.require_clip_read) is not bool:
            raise ValueError("require_clip_read must be boolean")
        for name in ("max_iterations", "frames_per_event", "working_memory_frames", "max_output_tokens"):
            if type(getattr(self, name)) is not int or getattr(self, name) < 1:
                raise ValueError(f"{name} must be a positive integer")
        if not math.isfinite(self.visual_fps) or self.visual_fps <= 0:
            raise ValueError("visual_fps must be positive and finite")


def parse_dictionary(raw):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("The model returned an empty answer")
    text = re.sub(r"^\x60\x60\x60(?:json|python)?\s*", "", raw.strip())
    text = re.sub(r"\s*\x60\x60\x60$", "", text)
    # Accept an unambiguous fenced dictionary even when the model adds a preamble.
    fenced = re.findall(r"```(?:json|python)?\s*([\s\S]*?)```", raw.strip())
    if len(fenced) == 1:
        text = fenced[0].strip()
    elif len(fenced) > 1:
        raise ValueError("Ambiguous response: multiple fenced dictionaries")
    if text.startswith("{%") and text.endswith("%}"):
        text = "{" + text[2:-2] + "}"

    try:
        result = json.loads(text)
    except json.JSONDecodeError:
        class Constants(ast.NodeTransformer):
            def visit_Name(self, node):
                values = {"true": True, "false": False, "null": None}
                return ast.copy_location(ast.Constant(values[node.id]), node) if node.id in values else node
        result = ast.literal_eval(Constants().visit(ast.parse(text, mode="eval")))
    if not isinstance(result, dict):
        raise ValueError("Expected a dictionary")
    return result


ANSWER_FIELDS = ("Confidence", "Answer", "Time Period", "Reason")

def filter_answer_fields(result, state, role):
    """Drop only extra top-level answer fields; never invent or change required values."""
    if not isinstance(result, dict):
        raise ValueError("Expected an answer dictionary")
    extra = {key:value for key,value in result.items() if key not in ANSWER_FIELDS}
    filtered = {key:result[key] for key in ANSWER_FIELDS if key in result}
    if extra:
        state.setdefault("trace", []).append({"role":"answer_fields_filtered", "answer_role":role,
            "discarded_fields":extra, "retained_result":filtered,
            "reason":"Keep only the four requested top-level answer fields; raw response remains in the API trace."})
        state["answer_field_filter_count"] = state.get("answer_field_filter_count", 0) + 1
    return filtered


def validate_answer(result, options, duration, forced=False):
    if set(result) != {"Confidence", "Answer", "Time Period", "Reason"}:
        raise ValueError("Answer must contain exactly the four required fields")
    if type(result["Confidence"]) is not bool or not isinstance(result["Reason"], str) or not isinstance(result["Answer"], str):
        raise ValueError("Invalid Confidence, Answer, or Reason type")
    if not result["Confidence"] and not forced:
        if result["Answer"] != "No Answer" or result["Time Period"] != "No Time":
            raise ValueError("An uncertain answer must use No Answer and No Time")
        return result
    if result["Answer"] not in options:
        raise ValueError("Answer is not one of the supplied options")
    periods = result["Time Period"]
    if forced and not result["Confidence"] and periods == "No Time":
        return result
    if not isinstance(periods, (list, tuple)) or not periods:
        raise ValueError("A confident answer needs supporting time intervals")
    normalized = []
    for pair in periods:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("Invalid time interval")
        a, b = pair
        if any(type(t) not in (int, float) or not math.isfinite(t) for t in pair):
            raise ValueError("Evidence times must be finite numbers")
        if not 0 <= a <= b <= duration + 0.1:
            raise ValueError("Evidence times fall outside this video")
        normalized.append([a, b])
    return dict(result, **{"Time Period": normalized})


def normalize_template(text):
    return re.sub(r"\{[^{}]*\}", lambda m: " ".join(m.group().split()), text.strip())


def fill_template(text, values):
    missing = [key for key in values if key not in text]
    if missing:
        raise ValueError(f"Missing prompt placeholders: {missing}")
    # Substitute in one pass so inserted evidence cannot become a placeholder.
    pattern = "|".join(re.escape(key) for key in values)
    return re.sub(pattern, lambda match: str(values[match.group()]), text)


def overlap(a, b):
    return a["start_seconds"] < b["end_seconds"] and a["end_seconds"] > b["start_seconds"]


# Implementation prompts, NOT verbatim paper prompts.
LOCALIZATION_DEFAULT = """Choose one unexplored event to inspect for this question.
Use the question and current memory to select the event most likely to supply
missing evidence. Do not answer the question. Return JSON with event_id (one of
the listed integer IDs) and Reason.
Question and options:
{question}
Current memory:
{memory}
Unexplored events:
{candidates}"""


LOCALIZATION_ID_OUTPUT = """Output a strictly standardized JSON dictionary:
"event_id": the integer event_id of one listed candidate.
"Reason": justification for selecting that event.
Copy an event_id from the listed candidates. The program resolves its exact time period.
Do not output a Time Period field or generate timestamps."""

def localization_template_for_protocol(template, protocol):
    """Preserve the localization task; replace the paper's timestamp output footer."""
    if protocol == "time_period":
        return template
    marker = "Output in a strictly standardized dictionary with two key-value pairs:"
    task, separator, _ = template.partition(marker)
    return task + LOCALIZATION_ID_OUTPUT if separator else template + "\n" + LOCALIZATION_ID_OUTPUT


ROUTER_DEFAULT = """Decide whether a few images from this event could resolve the
missing evidence. Choose YES for local perceptual details: colors, clothing,
object identity, readable text, spatial relations, visible states, or small
action details. Choose NO for missing chronology, scene sequences, durations,
or narrative links that require broader temporal coverage. For mixed questions,
follow the preceding failure reason. Return JSON with exactly Confidence
(boolean), Answer (YES or NO), Time Period (No Time), and Reason.
Question and options:
{question}
Selected event:
{event}
Previous failure reason:
{failure_reason}"""


def extract_frames(video_path, event, config):
    import av
    start, end = event["start_seconds"], event["end_seconds"]
    ideal = max(1, math.ceil((end - start) * config.visual_fps))
    count = min(ideal, config.frames_per_event)
    targets = ([start + (end-start)*i/count for i in range(count)]
               if ideal > config.frames_per_event else
               [start + i/config.visual_fps for i in range(count)])
    result, index = [], 0
    with av.open(str(video_path)) as container:
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        origin = float(stream.start_time * stream.time_base) if stream.start_time is not None else None
        if origin is None:
            first = next((f for f in container.decode(video=0) if f.time is not None), None)
            if first is None:
                return []
            origin = float(first.time)
        # Seek to the preceding keyframe, then decode forward to the unchanged sampling targets.
        container.seek(int((targets[0] + origin) / float(stream.time_base)), stream=stream,
                       backward=True, any_frame=False)
        for frame in container.decode(video=0):
            if frame.time is None:
                continue
            if origin is None:
                origin = float(frame.time)
            timestamp = max(0.0, float(frame.time) - origin)
            if timestamp >= end or index >= len(targets):
                break
            if timestamp < targets[index]:
                continue
            image = frame.to_image().convert("RGB")
            if config.max_frame_side is not None:
                if config.max_frame_side < 1:
                    raise ValueError("max_frame_side must be positive")
                image.thumbnail((config.max_frame_side, config.max_frame_side))
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=90)
            result.append({"timestamp": timestamp, "data_url":
                "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")})
            while index < len(targets) and targets[index] <= timestamp:
                index += 1
    return result


class CFDPipeline:
    def __init__(self, client, model, video_path, cache_dir, prompt_dir, output_dir,
                 config=None, frame_extractor=extract_frames, progress=print):
        self.client, self.model = client, model
        self.video_path = Path(video_path)
        if not self.video_path.is_file():
            raise FileNotFoundError(self.video_path)
        self.cache_dir, self.prompt_dir = Path(cache_dir), Path(prompt_dir)
        self.output_dir = Path(output_dir)
        self.config = config or Config()
        self.asr_memory = None
        if self.config.asr_enabled:
            from cfd_asr_memory import ASRMemory
            self.asr_memory = ASRMemory(self.config.asr_transcript_path, self.video_path)
        self.frame_extractor, self.progress = frame_extractor, progress
        self.events = self._load("events_original_prompt", "event_*.json")
        self.clips = self._load("clips_original_prompt", "clip_*.json")
        self.duration = max(e["end_seconds"] for e in self.events)
        ids = [e["event_id"] for e in self.events]
        if any(type(i) is not int for i in ids) or len(ids) != len(set(ids)):
            raise ValueError("Event IDs must be unique integers")
        self.memory_placeholder = "{Current Memory List (Time Period + Content Description)}"
        self.question_placeholder = "{Question and Options}"
        self.answer_template = normalize_template(
            (self.prompt_dir / "answer_prompt_original.txt").read_text(encoding="utf-8"))
        fill_template(self.answer_template, {self.memory_placeholder: "", self.question_placeholder: ""})
        self.localization_path = self.prompt_dir / "localization_prompt_original.txt"
        self.router_path = self.prompt_dir / "router_prompt_original.txt"
        self.localization_template = (normalize_template(self.localization_path.read_text(encoding="utf-8"))
                                      if self.localization_path.exists() else LOCALIZATION_DEFAULT)
        self.router_template = (normalize_template(self.router_path.read_text(encoding="utf-8"))
                                if self.router_path.exists() else ROUTER_DEFAULT)

    def _load(self, folder, pattern):
        paths = sorted((self.cache_dir / folder).glob(pattern))
        if not paths:
            raise FileNotFoundError(f"No cached memory in {self.cache_dir / folder}")
        records = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
        for record in records:
            a, b = record["start_seconds"], record["end_seconds"]
            if any(type(t) not in (int, float) or not math.isfinite(t) for t in [a,b]) or not 0 <= a < b:
                raise ValueError("Invalid cached memory interval")
            if not isinstance(record.get("caption"), str) or not record["caption"].strip():
                raise ValueError("Empty cached caption")
            if record.get("video") and Path(record["video"]).resolve() != self.video_path.resolve():
                raise ValueError("Cached memory belongs to a different video")
        return sorted(records, key=lambda record: record["start_seconds"])

    def _memory(self, bank):
        blocks = []
        for event in self.events:
            text = f"[{event['start_seconds']:.3f}, {event['end_seconds']:.3f}] seconds\n{event['caption']}"
            if event["event_id"] in bank:
                text += "\nMore details:\n" + "\n".join(
                    f"  [{c['start_seconds']:.3f}, {c['end_seconds']:.3f}] seconds: {c['caption']}"
                    for c in bank[event["event_id"]])
            blocks.append(text)
        return "\n\n".join(blocks)

    def _call(self, role, prompt, state, frames=()):
        if self.asr_memory is not None:
            tick = time.perf_counter()
            selected = () if role.startswith("localization") else state.get("explored_event_ids", ())
            evidence = self.asr_memory.context(
                state.get("asr_query", ""), self.events, selected,
                self.config.asr_max_characters, self.config.asr_global_windows)
            prompt += evidence.pop("block")
            state["trace"].append({"role": "asr_evidence", "target_role": role,
                "seconds": time.perf_counter() - tick, **evidence})
        content = []
        for frame in frames:
            content.extend([
                {"type": "text", "text": f"Video timestamp: {frame['timestamp']:.3f} seconds"},
                {"type": "image_url", "image_url": {"url": frame["data_url"]}},
            ])
        content.append({"type": "text", "text": prompt})
        messages = [{"role":"user", "content":content}]
        if role == "router" or role.startswith("router_"):
            from cfd_json_output import ROUTER_CONTRACT
            messages.insert(0,{"role":"system", "content":ROUTER_CONTRACT})
        kwargs = {"model": self.model, "messages": messages,
                  "max_tokens": self.config.max_output_tokens}
        if self.config.disable_thinking:
            kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
        started = time.perf_counter()
        self.progress(f"{role}: {len(frames)} image(s)")
        response = self.client.chat.completions.create(**kwargs)
        choice = response.choices[0]
        usage = getattr(response, "usage", None)
        state["trace"].append({
            "role": role, "seconds": time.perf_counter()-started,
            "frame_timestamps": [f["timestamp"] for f in frames],
            "raw_output": choice.message.content or "", "finish_reason": choice.finish_reason,
            "actual_model": getattr(response,"model",self.model),
            "usage": usage.model_dump(mode="json") if hasattr(usage, "model_dump") else None,
        })
        state["frames_submitted"] += len(frames)
        if choice.finish_reason == "length":
            raise ValueError(f"{role}: response truncated; increase max_output_tokens")
        return parse_dictionary(choice.message.content or "")

    def _record_answer_state(self, result, state, role):
        """Count the result seen by the loop, including any subclass scope deferral."""
        uncertain = not result["Confidence"]
        state["consecutive_uncertain_answers"] = state.get("consecutive_uncertain_answers", 0) + 1 if uncertain else 0
        state["uncertain_answer_count"] = state.get("uncertain_answer_count", 0) + int(uncertain)
        state.setdefault("answer_loop_history", []).append({"role":"answer_loop_progress", "answer_role":role,
            "retrieval_round":state.get("iterations",0), "max_retrieval_rounds":self.config.max_iterations,
            "answer_attempt":state.get("answer_attempt_count",0),
            "consecutive_uncertain_answers":state["consecutive_uncertain_answers"],
            "uncertain_answer_count":state["uncertain_answer_count"]})

    def _answer_budget_prompt(self, role, options, state, fallback):
        current = state.get("iterations",0)
        remaining = max(0,self.config.max_iterations-current)
        details = {"stage":role, "retrieval_round":current,
            "max_retrieval_rounds":self.config.max_iterations,
            "budget_remaining_rounds":remaining,
            "available_further_search_rounds":0 if fallback else remaining,
            "answer_attempt":state.get("answer_attempt_count",0),
            "consecutive_uncertain_answers":state.get("consecutive_uncertain_answers",0),
            "total_uncertain_answers":state.get("uncertain_answer_count",0),
            "answer_validation_retries":state.get("answer_validation_retry_count",0),
            "FINAL_FALLBACK":bool(fallback),
            "search_stop_reason":state.get("search_stop_reason")}
        text = "\nProgram-controlled question-answer loop state:\n" + json.dumps(details,ensure_ascii=False)
        text += ("\nThese are authoritative program counters for this question, not video timestamps or evidence. "
            "Retrieval round 0 is the initial coarse-memory pass. Format corrections do not grant extra retrieval rounds. "
            "Use exactly Confidence, Answer, Time Period, Reason; do not add type or other fields.")
        if fallback:
            text += ("\nFINAL_FALLBACK=true: evidence search has ended. This stage overrides the earlier permission to "
                "return No Answer. Select exactly one of the supplied option letters: " + ", ".join(options) + ". "
                "Answer must never be No Answer, null, YES, or NO in this stage. If evidence is incomplete, "
                "set Confidence=false, choose the best-supported available option, explain the uncertainty in Reason, "
                "and use No Time if no supporting interval exists. Do not fabricate facts to justify the choice. "
                "Do not request another search or restart the loop.")
        else:
            text += ("\nFINAL_FALLBACK=false: perform this normal evidence assessment. If the decisive evidence is absent, "
                "return Confidence=false, Answer=No Answer, Time Period=No Time and state the missing evidence. "
                "After the final permitted retrieval round is finished, the program will issue a separate "
                "FINAL_FALLBACK=true request; that final request must return an option letter.")
        state.setdefault("answer_budget_prompts", []).append(details)
        return text

    def _answer(self, role, question, options, bank, frames, state, fallback=False):
        state["answer_attempt_count"] = state.get("answer_attempt_count",0) + 1
        prompt = fill_template(self.answer_template, {
            self.memory_placeholder: self._memory(bank), self.question_placeholder: question})
        if fallback:
            prompt += (
                "\nEvidence search has ended. Choose the best-supported option even if uncertainty remains. "
                "Return the same four fields. Confidence must reflect evidence sufficiency, but Answer must "
                "be an option letter. Time Period may be No Time if no supporting interval is established.")
        if frames:
            prompt += (
                "\nAdditional visual evidence: the attached timestamped frames are observations from this video. "
                "For this visual-answer stage, use both these frames and the text descriptions as evidence. "
                "You may answer from directly visible details in the frames even when the rough text omits them. "
                "The earlier restriction to text-only evidence does not apply to this visual-answer stage. "
                "Use the same four dictionary fields and a single answer-option letter.")
        prompt += (
            "\nEvidence sufficiency guard (reproduction extension): "
            "Do not treat guesses, plausible assumptions, common-sense expectations, or option wording as observed evidence. "
            "Base factual claims only on explicit statements in the supplied memories or details directly visible in attached frames. "
            "A missing detail is unknown, not evidence of absence. "
            "Do not infer left/right position merely from people facing each other, or infer a sequence from a single scene. "
            "Verify that the evidence supports the detail needed to distinguish the candidate options. "
            "If that decisive detail is unavailable during a normal answer attempt, return Confidence=false, "
            "Answer=No Answer, Time Period=No Time, and explain the specific missing evidence in Reason. "
            "For the final forced-choice fallback only, follow its existing output rule, but do not label a guess as certain "
            "or invent supporting evidence; explicitly identify the evidence gap."
        )
        prompt += self._answer_budget_prompt(role, options, state, fallback)
        correction = ""
        for validation_attempt in range(2):
            call_role = role if validation_attempt == 0 else role + "_validation_retry"
            raw_result = self._call(call_role, prompt + correction, state, frames)
            filtered = filter_answer_fields(raw_result, state, call_role)
            try:
                return validate_answer(filtered, options, self.duration, forced=fallback)
            except ValueError as exc:
                state["trace"].append({"role":"answer_validation_rejected", "answer_role":role,
                    "validation_attempt":validation_attempt+1, "error":str(exc),
                    "filtered_result":filtered, "will_retry":validation_attempt==0})
                if validation_attempt:raise
                state["answer_validation_retry_count"] = state.get("answer_validation_retry_count",0) + 1
                correction = ("\nYour previous response failed the current-stage output contract: " + str(exc) +
                    ". Correct it once using the same question and evidence; no additional retrieval has occurred. "
                    "Keep exactly the four required fields. Previous filtered response:\n" +
                    json.dumps(filtered,ensure_ascii=False) + "\n" +
                    self._answer_budget_prompt(role, options, state, fallback))


    def _localize(self, question, tried, bank, state):
        candidates = [e for e in self.events if e["event_id"] not in tried]
        allowed_ids = [e["event_id"] for e in candidates]
        if not candidates:
            return None
        if len(candidates) == 1:
            state["trace"].append({"role": "localization", "event_id": candidates[0]["event_id"],
                                   "method": "only_remaining_event", "candidate_event_ids": allowed_ids,
                                   "selection_protocol": self.config.localization_protocol,
                                   "resolved_event_id": candidates[0]["event_id"],
                                   "resolved_time_period": [candidates[0]["start_seconds"], candidates[0]["end_seconds"]]})
            return candidates[0]
        candidate_text = "\n".join(
            f"event_id={e['event_id']} [{e['start_seconds']}, {e['end_seconds']}] {e['caption']}"
            for e in candidates)
        template = localization_template_for_protocol(self.localization_template, self.config.localization_protocol)
        if self.localization_path.exists():
            prompt = fill_template(template, {
                "{video length}": self.duration, self.memory_placeholder: candidate_text,
                self.question_placeholder: question, "{Already Searched Time Periods}": str([
                    [e["start_seconds"],e["end_seconds"]] for e in self.events if e["event_id"] in tried])})
        else:
            # Keep explored descriptions out of the localization input. Answering
            # still sees the complete cumulative memory through _answer().
            retrieval_context = ("Previous evidence gap: " + state.get("retrieval_gap", "Not specified") +
                                 "\nAlready explored event IDs (not selectable): " + json.dumps(sorted(tried)))
            prompt = fill_template(template, {
                "{question}": question, "{memory}": retrieval_context, "{candidates}": candidate_text})
        prompt += ("\nCandidate constraint: select exactly one of the listed candidates. "
                   "Allowed integer event IDs: " + json.dumps(allowed_ids) +
                   ". Do not select an explored or unlisted event.")
        if self.config.localization_protocol == "event_id":
            prompt += " Return event_id and Reason only; the program looks up the exact interval."
        else:
            prompt += " If returning Time Period, copy exactly one candidate interval; do not invent a new interval."

        def match_candidate(result):
            flat_period = None
            if self.config.localization_protocol == "event_id":
                if "event_id" not in result or set(result) - {"event_id", "Reason"}:
                    raise ValueError("Localization requires event_id; timestamp or extra fields are not accepted")
                if "Reason" in result and not isinstance(result["Reason"], str):
                    raise ValueError("Localization Reason must be a string")
            if "event_id" in result:
                if type(result["event_id"]) is not int:
                    raise ValueError("event_id must be an integer")
                matches = [e for e in candidates if e["event_id"] == result["event_id"]]
            else:
                periods = result.get("Time Period")
                # Both spellings denote one interval. Preserve the exact endpoints
                # and retain the ordinary finite/candidate/unexplored checks.
                if (isinstance(periods, (list, tuple)) and len(periods) == 2
                        and all(type(t) in (int, float) and math.isfinite(t) for t in periods)):
                    flat_period = list(periods)
                    periods = [periods]
                if not isinstance(periods, (list, tuple)) or len(periods) != 1:
                    raise ValueError("Localization must select exactly one interval")
                pair = periods[0]
                if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                    raise ValueError("Invalid localization interval")
                if any(type(t) not in (int, float) or not math.isfinite(t) for t in pair):
                    raise ValueError("Invalid localization timestamps")
                matches = [e for e in candidates if abs(e["start_seconds"]-pair[0]) <= .1
                           and abs(e["end_seconds"]-pair[1]) <= .1]
            if len(matches) != 1:
                raise ValueError("Localization selected an invalid or already explored event")
            if flat_period is not None:
                state["trace"].append({"role": "localization_interval_normalized",
                    "original_period": flat_period, "normalized_periods": [flat_period],
                    "event_id": matches[0]["event_id"], "semantic_selection_changed": False,
                    "additional_API_call": False})
            return matches[0]

        for attempt in range(2):
            result = self._call("localization", prompt, state,
                                list(state.get("_visual_working_memory", ())))
            call_trace = state["trace"][-1]
            call_trace.update(localization_attempt=attempt+1, candidate_event_ids=allowed_ids,
                              selection_protocol=self.config.localization_protocol)
            try:
                event = match_candidate(result)
                call_trace.update(resolved_event_id=event["event_id"],
                                  resolved_time_period=[event["start_seconds"], event["end_seconds"]])
                return event
            except ValueError as exc:
                state["trace"].append({"role": "localization_selection_rejected", "attempt": attempt+1,
                    "candidate_event_ids": allowed_ids, "returned_selection": result,
                    "reason": str(exc), "will_retry": attempt == 0})
                if attempt == 0:
                    prompt += ("\nYour previous selection was rejected: " + str(exc) +
                               ". Return one legal selection using only these allowed IDs: " +
                               json.dumps(allowed_ids) + ". Follow the requested output format.")
        # No arbitrary replacement event: let the query loop use its normal fallback.
        return None

    def _route(self, question, event, reason, state):
        if self.router_path.exists():
            prompt = fill_template(self.router_template, {
                "{start}": event["start_seconds"], "{end}": event["end_seconds"],
                "{Event Memory}": event["caption"], "{Reason}": reason,
                self.question_placeholder: question})
        else:
            prompt = fill_template(self.router_template, {
                "{question}": question, "{event}": json.dumps(event, ensure_ascii=False),
                "{failure_reason}": reason})
        correction = ""
        for attempt in range(2):
            result = None
            try:
                role = "router" if attempt == 0 else "router_validation_retry"
                result = self._call(role,prompt+correction,state)
                result = filter_answer_fields(result,state,role)
                if set(result) != set(ANSWER_FIELDS):
                    raise ValueError("Router must contain exactly its four required fields")
                if not isinstance(result["Answer"],str) or result["Answer"] not in {"YES","NO"}:
                    raise ValueError("Router must return YES or NO")
                if type(result["Confidence"]) is not bool or result["Time Period"] != "No Time" or not isinstance(result["Reason"],str):
                    raise ValueError("Invalid router field types or Time Period")
                return result["Answer"] == "YES"
            except ValueError as exc:
                state["trace"].append({"role":"router_selection_rejected", "attempt":attempt+1,
                    "returned_result":result, "error":str(exc), "will_retry":attempt==0})
                if attempt:
                    state["trace"].append({"role":"router_budget_exhausted",
                        "reason":"Two invalid routing responses; no routing decision inferred. End search and use final QA fallback."})
                    return None
                state["router_validation_retry_count"] = state.get("router_validation_retry_count",0) + 1
                correction = ("\nThis request is only a VISUAL_NEED_ROUTER decision, not question answering. "
                    "Your previous routing response was invalid: " + str(exc) +
                    ". Return exactly Confidence (boolean), Answer (YES or NO), Time Period (No Time), and Reason (string). "
                    "Choose the routing decision for whether images could help; do not answer the original question. "
                    "Previous parsed result: " + json.dumps(result,ensure_ascii=False))

    def run(self, question, options):
        if not isinstance(options,dict) or not options or not question.strip():
            raise ValueError("Supply a question and an options dictionary")
        for key,value in options.items():
            if not isinstance(key,str) or len(key)!=1 or not key.isascii() or not key.isalpha() or not key.isupper():
                raise ValueError("Option letters must be single uppercase ASCII letters")
            if not isinstance(value,str) or not value.strip():
                raise ValueError("Each option needs text")
        normalized_question,time_conversions=question,[]
        if self.config.normalize_question_times:
            from cfd_time_normalization import normalize_question_times
            normalized_question,time_conversions=normalize_question_times(question)
        question_text = normalized_question.strip()+"\nOptions:\n"+"\n".join(f"{k}. {v}" for k,v in options.items())
        state = {"trace":[], "frames_extracted":0, "frames_submitted":0,
                 "explored_event_ids":[], "iterations":0, "clip_memory_reads":[],
                 "answer_attempt_count":0, "consecutive_uncertain_answers":0,
                 "uncertain_answer_count":0, "answer_validation_retry_count":0, "answer_field_filter_count":0}
        if self.asr_memory is not None:
            state["asr_query"] = normalized_question
            state["asr_source"] = {"path": str(self.asr_memory.path), "sha256": self.asr_memory.sha256,
                "audio_present": self.asr_memory.data["audio_present"], "human_verified": False}
        bank,tried = {},set()
        frames = deque(maxlen=self.config.working_memory_frames)
        # Algorithm 1 carries the same FIFO W into later localization and answers.
        # Keep this query-local reference private; never serialize encoded images.
        state["_visual_working_memory"] = frames
        started = time.perf_counter()
        result,error,termination = None,None,None
        try:
            result = self._answer("story_answer",question_text,options,bank,(),state)
            self._record_answer_state(result,state,"story_answer")
            if result["Confidence"] and not self.config.require_clip_read:
                termination = "story_confident"
            else:
                if result["Confidence"] and self.config.require_clip_read:
                    state["trace"].append({"role":"story_answer_deferred","reason":"require_clip_read enabled: a confident coarse answer cannot terminate before a clip-memory pass"})
                for iteration in range(self.config.max_iterations):
                    if len(tried)==len(self.events):
                        state["search_stop_reason"] = "all_events_explored"
                        break
                    state["iterations"]=iteration+1
                    state["retrieval_gap"] = result.get("Reason", "")
                    event = self._localize(question_text,tried,bank,state)
                    if event is None:
                        state["search_stop_reason"] = "no_legal_localization_after_bounded_retry"
                        state["trace"].append({"role":"localization_budget_exhausted",
                            "reason":"No legal selection after at most one semantic retry; proceeding to fallback"})
                        if self.config.require_clip_read and not state["clip_memory_reads"]:
                            raise ValueError("Unable to read required clip memory after bounded localization retry")
                        break
                    tried.add(event["event_id"])
                    state["explored_event_ids"].append(event["event_id"])
                    details = [c for c in self.clips if overlap(c,event)]
                    if not details:
                        raise ValueError(f"Missing clip memory for event {event['event_id']}")
                    bank[event["event_id"]] = details
                    state["clip_memory_reads"].append({"event_id":event["event_id"],"clip_count":len(details),"clip_intervals":[[c["start_seconds"],c["end_seconds"]] for c in details]})
                    result = self._answer("clip_answer",question_text,options,bank,list(frames),state)
                    self._record_answer_state(result,state,"clip_answer")
                    if result["Confidence"]:
                        termination="clip_confident"
                        break
                    routing = self._route(question_text,event,result["Reason"],state)
                    if routing is None:
                        state["search_stop_reason"] = "router_invalid_after_bounded_retry"
                        break
                    if not routing:
                        frames.clear()
                        state["trace"].append({"role":"visual_memory_cleared","event_id":event["event_id"]})
                        continue
                    new_frames = self.frame_extractor(self.video_path,event,self.config)
                    if not new_frames or len(new_frames)>self.config.frames_per_event:
                        raise ValueError("Frame extractor returned zero frames or exceeded the event budget")
                    state["frames_extracted"] += len(new_frames)
                    frames.extend(new_frames)
                    result = self._answer("visual_answer",question_text,options,bank,list(frames),state)
                    self._record_answer_state(result,state,"visual_answer")
                    if result["Confidence"]:
                        termination="visual_confident"
                        break
                if termination is None:
                    state.setdefault("search_stop_reason", "max_iterations_reached" if state["iterations"] >= self.config.max_iterations else "search_exhausted")
                    result = self._answer("fallback",question_text,options,bank,list(frames),state,fallback=True)
                    self._record_answer_state(result,state,"fallback")
                    termination="budget_fallback"
        except Exception as exc:
            error={"type":type(exc).__name__, "message": str(exc) if isinstance(exc,(ValueError,FileNotFoundError))
                   else "API/runtime failure; inspect the exception locally."}
            raise
        finally:
            state.pop("_visual_working_memory", None)
            record={"visual_working_memory_policy":"fifo_to_localization_and_clip_answers_v1",
                "question":question,"time_conversions":time_conversions,"model_question_text":question_text,"options":options,"video":str(self.video_path),"model":self.model,
                "config":asdict(self.config),"answer":result,"termination":termination,"error":error,
                **state,"elapsed_seconds":time.perf_counter()-started,
                "prompt_sources":{"answer":"user_provided_original",
                    "localization":("event_id_protocol_adaptation" if self.config.localization_protocol == "event_id" else
                        "user_provided_original" if self.localization_path.exists() else "implementation_paraphrase"),
                    "router":"user_provided_original" if self.router_path.exists() else "implementation_paraphrase"},
                "localization_template_source_sha256":hashlib.sha256(self.localization_template.encode()).hexdigest(),
                "prompt_sha256":{k:hashlib.sha256(v.encode()).hexdigest() for k,v in {
                    "answer":self.answer_template,
                    "localization":localization_template_for_protocol(self.localization_template, self.config.localization_protocol),
                    "router":self.router_template}.items()}}
            self.output_dir.mkdir(parents=True,exist_ok=True)
            path=self.output_dir/f"query_{time.time_ns()}_{uuid.uuid4().hex[:8]}.json"
            path.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding="utf-8")
            self.last_record,self.last_output=record,path
        return record

