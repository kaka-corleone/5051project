"""FR unique-source-frame quota. Legacy submission-quota module stays unchanged."""
from dataclasses import replace,asdict
import math
from cfd_frame_router import FrameRouterConfig,BudgetConfig,query_hash,load_prompt,ANCHORS

def frame_key(frame):
    timestamp=frame.get("timestamp")
    if type(timestamp) not in (int,float) or not math.isfinite(timestamp) or timestamp<0:
        raise ValueError("A frame needs a finite nonnegative source timestamp")
    return float(timestamp or 0).hex()

def load_unique_prompt(root,budget=None):
    prompt=load_prompt(root,budget or BudgetConfig())
    prompt=prompt.replace("image-submission","unique-frame").replace("images","distinct source frames")
    return prompt+("\nBudget unit: distinct source frames, identified by source timestamps within one video/question. "
        "Resubmitting an already admitted frame in another call does not consume new-frame quota. "
        "Every image submission still incurs normal API input tokens.")

def with_unique_frame_router(base):
    class UniqueFrameRoutedPipeline(base):
        def __init__(self,*args,frame_router=None,**kwargs):
            self.frame_router=frame_router or FrameRouterConfig()
            if not isinstance(self.frame_router,FrameRouterConfig):raise TypeError("Invalid frame_router")
            self._active=None;self._seen=set();self._submissions=0
            super().__init__(*args,**kwargs)
            self._original_extractor=self.frame_extractor
            self.frame_extractor=self._extract_unique_budgeted

        def _policy(self,state):
            return state.setdefault("frame_router",{
                "enabled":True,"version":"unique_source_frames_v1","budget_unit":"unique_source_frame",
                "route":dict(self._active),"config":asdict(self.frame_router),
                "unique_frame_ceiling":self._active["frames"],"unique_frames_reserved":0,
                "image_submissions_reserved":0,"repeated_image_submissions":0,
                "exhausted":False,"unique_source_timestamps":[]})

        def _admit(self,frames):
            admitted=[];fresh=set()
            for f in frames:
                k=frame_key(f)
                if k in self._seen or k in fresh:
                    admitted.append(f)
                elif len(self._seen)+len(fresh)<self._active["frames"]:
                    admitted.append(f);fresh.add(k)
            return admitted,fresh

        def _extract_unique_budgeted(self,video,event,config):
            if self._active is None:return self._original_extractor(video,event,config)
            left=self._active["frames"]-len(self._seen)
            if left<=0:return []
            count=min(left,config.frames_per_event)
            fps=max(config.visual_fps,count/(event["end_seconds"]-event["start_seconds"]))
            return self._original_extractor(video,event,replace(config,frames_per_event=count,visual_fps=fps))

        def run(self,question,options,route=None):
            if not self.frame_router.enabled:return super().run(question,options)
            if self._active is not None:raise RuntimeError("Pipeline is already running")
            if not isinstance(route,dict) or route.get("query_sha256")!=query_hash(question,options):
                raise ValueError("Question does not match frozen route")
            count=route.get("frames")
            if type(count) is not int or not 1<=count<=96 or route.get("evidence_anchor") not in ANCHORS:
                raise ValueError("Invalid unique-frame route")
            self._active=dict(route);self._seen=set();self._submissions=0
            try:return super().run(question,options)
            finally:self._active=None;self._seen=set();self._submissions=0

        def _answer(self,role,question,options,bank,frames,state,fallback=False):
            if self._active is None:return super()._answer(role,question,options,bank,frames,state,fallback)
            self._policy(state)
            # Do not slice W by remaining quota: known frames remain reusable.
            result=super()._answer(role,question,options,bank,list(frames),state,fallback)
            if self.frame_router.require_visual_pass and not self._seen and result["Confidence"]:
                return {"Confidence":False,"Answer":result["Answer"] if fallback else "No Answer",
                    "Time Period":"No Time","Reason":"Configured visual-entry ablation requires a visual pass."}
            return result

        def _localize(self,question,tried,bank,state):
            if self._active is not None:self._policy(state)["exhausted"]=len(self._seen)>=self._active["frames"]
            # W remains available even when no new frame can be admitted.
            return super()._localize(question,tried,bank,state)

        def _route(self,question,event,reason,state):
            if self._active is None:return super()._route(question,event,reason,state)
            if len(self._seen)>=self._active["frames"]:
                self._policy(state)["exhausted"]=True
                state["trace"].append({"role":"unique_frame_router_new_visual_skipped",
                    "event_id":event["event_id"],"reason":"No new-frame quota; bounded text search continues"})
                return False
            if self.frame_router.require_visual_pass and not self._seen:return True
            decision=super()._route(question,event,reason,state)
            if (decision is False and self.frame_router.high_budget_visual_entry and
                    self._active.get("route")=="high" and self._active["frames"]>=self.frame_router.high_budget_min_frames):
                return True
            return decision

        def _call(self,role,prompt,state,frames=()):
            if self._active is None:return super()._call(role,prompt,state,frames)
            policy=self._policy(state);frames,fresh=self._admit(list(frames))
            self._seen.update(fresh);self._submissions+=len(frames)
            policy.update(unique_frames_reserved=len(self._seen),
                image_submissions_reserved=self._submissions,
                repeated_image_submissions=self._submissions-len(self._seen),
                exhausted=len(self._seen)>=self._active["frames"],
                unique_source_timestamps=sorted(float.fromhex(k) for k in self._seen))
            assert len(self._seen)<=self._active["frames"]
            state["trace"].append({"role":"unique_frame_router_budget","target_role":role,
                "new_frames_this_call":len(fresh),"images_submitted_this_call":len(frames),
                "unique_frames_reserved":len(self._seen),"image_submissions_reserved":self._submissions})
            if not frames:return super()._call(role,prompt,state,frames)
            from cfd_json_output import JSONConstrainedClient
            previous=self.client
            # Explicit validation retries may reuse frames; no hidden network/format retries.
            if isinstance(previous,JSONConstrainedClient):
                raw=previous.client.with_options(max_retries=0) if hasattr(previous.client,"with_options") else previous.client
                single=JSONConstrainedClient(raw,retries=0)
                single.format_attempts=previous.format_attempts;single.context_provider=previous.context_provider
                self.client=single
            elif hasattr(previous,"with_options"):self.client=previous.with_options(max_retries=0)
            try:return super()._call(role,prompt,state,frames)
            finally:self.client=previous
    return UniqueFrameRoutedPipeline
