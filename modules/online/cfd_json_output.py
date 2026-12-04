"""API JSON mode with one bounded retry, without changing question content or choosing answers.
Official reference: https://api-docs.deepseek.com/guides/json_mode/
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

import copy,json,time,re
from types import SimpleNamespace
JSON_CONTRACT="""Output exactly one JSON object, without Markdown fences or surrounding explanations.
Preserve the user's task and evidence rules; this instruction changes representation only.
Use JSON booleans true/false, quoted strings, and arrays. Represent time intervals as [[start, end]], never Python tuples.
For question answering, use exactly Confidence, Answer, Time Period, Reason. Confidence is boolean; Answer is a single supplied option letter or No Answer; Reason is a string. Time Period is a list of numeric [start,end] pairs, or the string No Time when appropriate.
For question answering, if the current user request states FINAL_FALLBACK=true, Answer must be one supplied option letter even when Confidence=false; the normal No Answer rule and uncertain example below do not apply to that final stage. Never include a top-level type field in the output.
Example of an uncertain answer's JSON format only: {"Confidence": false, "Answer": "No Answer", "Time Period": "No Time", "Reason": "The available evidence is insufficient."}
For localization, follow its requested fields, using an integer event_id and string Reason where requested.
For visual-need routing, follow its four requested fields with Answer YES or NO.
Do not expose preliminary reasoning before the object; place the requested evidence explanation in Reason."""


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field: " + key)
        result[key] = value
    return result


def repair_premature_answer_close(raw):
    """Repair only {Confidence, Answer, Time Period}, Reason: string}.

    Parse all values as JSON; remove exactly the premature object-closing brace.
    Do not synthesize values or accept extra text, duplicate fields, or truncation.
    """
    decoder = json.JSONDecoder(object_pairs_hook=_unique_fields)
    text = raw.strip()
    prefix, end = decoder.raw_decode(text)
    if not isinstance(prefix, dict) or set(prefix) != {"Confidence", "Answer", "Time Period"}:
        raise ValueError("Not the supported premature-close shape")
    if type(prefix["Confidence"]) is not bool or not isinstance(prefix["Answer"], str):
        raise ValueError("Invalid answer field types")
    periods = prefix["Time Period"]
    if not (isinstance(periods, list) or periods == "No Time"):
        raise ValueError("Invalid Time Period type")
    match = re.match(r'\s*,\s*"Reason"\s*:\s*', text[end:])
    if not match:
        raise ValueError("Missing standalone Reason field")
    reason_start = end + match.end()
    reason, reason_end = decoder.raw_decode(text, reason_start)
    if not isinstance(reason, str) or text[reason_end:].strip() != "}":
        raise ValueError("Ambiguous, incomplete, or trailing content")
    # Keep every original character except the one demonstrably premature brace.
    repaired = text[:end-1] + text[end:]
    value = json.loads(repaired, object_pairs_hook=_unique_fields)
    if value != dict(prefix, Reason=reason):
        raise ValueError("Repair changed field values")
    return repaired

ROUTER_CONTRACT = """CFD_TASK_ROLE: VISUAL_NEED_ROUTER
Your only task is to decide whether inspecting a few frames from the selected video event could resolve the stated evidence gap. You are not answering the original multiple-choice question.
Return exactly one JSON object with exactly four fields:
Confidence: boolean indicating certainty about the routing decision.
Answer: exactly YES or NO, as an uppercase JSON string, regardless of Confidence.
Time Period: exactly the string No Time.
Reason: a string explaining whether images from this event could supply the missing evidence.
YES means inspect frames for local visible attributes, readable text, spatial relations, visible states, or small action details.
NO means images from this event would not resolve the gap, for example when broader chronology or narrative links are needed.
Choose one routing decision even if uncertain; do not choose any multiple-choice answer letter or use an abstention value. Do not add a type field, Markdown, or extra commentary.
"""

class JSONConstrainedClient:
    contract_name='api_json_object_v4_role_isolated_audited_brace_repair'
    def __init__(self,client,retries=1):
        if type(retries) is not int or not 0<=retries<=1:raise ValueError('retries must be 0 or 1')
        self.client,self.retries=client,retries
        self.chat=SimpleNamespace(completions=SimpleNamespace(create=self.create))
        self.format_attempts=[]
        self.context_provider=None
    def create(self,**kwargs):
        request=copy.deepcopy(kwargs)
        request['response_format']={'type':'json_object'}
        is_router=any(m.get('role')=='system' and m.get('content')==ROUTER_CONTRACT for m in request['messages'])
        selected_contract=ROUTER_CONTRACT if is_router else JSON_CONTRACT
        messages=[m for m in request['messages'] if not (m.get('role')=='system' and m.get('content')==ROUTER_CONTRACT)]
        request['messages']=[{'role':'system','content':selected_contract}]+messages
        # The router owns one combined syntax/schema retry budget in CFDPipeline._route.
        # Do not multiply it by a second format-retry layer.
        retry_limit=0 if is_router else self.retries
        for attempt in range(retry_limit+1):
            started=time.perf_counter()
            response=self.client.chat.completions.create(**request)
            choice=response.choices[0]
            error=None
            repaired_content=None
            raw_content=choice.message.content or ''
            try:
                if choice.finish_reason=='length':raise ValueError('JSON response reached output token limit')
                value=json.loads(raw_content, object_pairs_hook=_unique_fields)
                if not isinstance(value,dict):raise ValueError('Expected a JSON object')
            except (ValueError,TypeError) as exc:
                error=type(exc).__name__+': '+str(exc)
                if choice.finish_reason != 'length':
                    try:
                        repaired_content=repair_premature_answer_close(raw_content)
                    except (ValueError,TypeError):
                        pass
            usage=getattr(response,'usage',None)
            usage=usage.model_dump(mode='json') if hasattr(usage,'model_dump') else usage if isinstance(usage,dict) else None
            context=self.context_provider() if self.context_provider else {}
            images=sum(part.get('type')=='image_url' for message in request['messages'] if isinstance(message.get('content'),list) for part in message['content'])
            self.format_attempts.append({'usage':usage,'context':context,'images_submitted':images,'actual_model':getattr(response,'model',request.get('model')),'attempt':attempt+1,'seconds':time.perf_counter()-started,
                'finish_reason':choice.finish_reason,'valid_json_object':error is None,'error':error,
                'json_contract_role':'visual_need_router' if is_router else 'general','raw_output':raw_content,'format_repaired':repaired_content is not None,
                'repair_method':'remove_premature_close_before_reason' if repaired_content is not None else None,
                'normalized_output':repaired_content})
            if repaired_content is not None:
                normalized_response=copy.deepcopy(response)
                normalized_response.choices[0].message.content=repaired_content
                return normalized_response
            if error is None:return response
            if attempt==retry_limit:raise ValueError('JSON output remained invalid after bounded format retry')
            request['messages'][0]['content']=selected_contract+'\nThe previous response was empty, truncated, or invalid JSON. Return a concise valid JSON object only.'
