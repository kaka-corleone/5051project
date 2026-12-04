"""Deterministic time conversion notes. Does not constrain retrieval or modify answers."""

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

import re,math
CLOCK=re.compile(r'(?<![\w:])(?P<a>\d{1,4}):(?:(?P<b>\d{2}):)?(?P<s>[0-5]\d(?:\.\d+)?)(?![\d:])')
ZH=re.compile(r'(?<![\d.])(?:(?P<h>\d+(?:\.\d+)?)\s*(?:小时|小時))?\s*(?:(?P<m>\d+(?:\.\d+)?)\s*(?:分钟|分鐘|分))?\s*(?:(?P<s>\d+(?:\.\d+)?)\s*秒)?')
EN=re.compile(r'(?<![\w.])(?:(?P<h>\d+(?:\.\d+)?)\s*(?:hours?|hrs?)\b)?\s*(?:(?P<m>\d+(?:\.\d+)?)\s*(?:minutes?|mins?)\b)?\s*(?:(?P<s>\d+(?:\.\d+)?)\s*(?:seconds?|secs?)\b)?',re.I)
def normalize_question_times(question):
    found=[]
    for match in CLOCK.finditer(question):
        a=int(match['a']);b=match['b']
        if b is not None and int(b)>=60:continue
        seconds=a*60+float(match['s']) if b is None else a*3600+int(b)*60+float(match['s'])
        found.append({'text':match.group(),'start':match.start(),'end':match.end(),'seconds':seconds,'notation':'MM:SS' if b is None else 'HH:MM:SS'})
    for pattern,notation in [(ZH,'explicit Chinese units'),(EN,'explicit English units')]:
        for match in pattern.finditer(question):
            if not any(match.groupdict().values()):continue
            start=match.start()+len(match.group())-len(match.group().lstrip());end=match.end()
            if any(start<x['end'] and end>x['start'] for x in found):continue
            seconds=sum(float(match[k] or 0)*mult for k,mult in [('h',3600),('m',60),('s',1)])
            if math.isfinite(seconds):found.append({'text':question[start:end],'start':start,'end':end,'seconds':seconds,'notation':notation})
    found.sort(key=lambda x:x['start'])
    if not found:return question,[]
    notes='\n'.join('- '+x['text']+' = '+format(x['seconds'],'.12g')+' seconds' for x in found)
    return question+'\n\nProgram-computed time conversions (video-relative seconds):\n'+notes+'\nThese notes only convert units. Preserve whether an expression denotes a timestamp, duration, or range. They do not establish evidence or change the question. No event or answer has been selected by this preprocessing.',found
