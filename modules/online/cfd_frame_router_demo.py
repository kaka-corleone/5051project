"""Question-only FR scoring and quota allocation; import has no API side effects."""
from cfd_frame_router import BudgetConfig,query_hash,score_question,allocate
from cfd_frame_router_unique import load_unique_prompt

def validate_questions(questions):
    if not isinstance(questions,list) or not questions:raise ValueError("Provide a nonempty question batch")
    ids=[]
    for q in questions:
        if not isinstance(q,dict) or not isinstance(q.get("question_id"),str) or not q["question_id"]:
            raise ValueError("Each question needs a nonempty string question_id")
        query_hash(q["question"],q["options"]);ids.append(q["question_id"])
    if len(set(ids))!=len(ids):raise ValueError("Duplicate question IDs")
    return questions

def prepare_routes(client,model,root,questions,budget=None,audit_sink=None):
    questions=validate_questions(questions);budget=budget or BudgetConfig()
    prompt=load_unique_prompt(root,budget)
    scores=[score_question(client,model,prompt,q["question_id"],q["question"],q["options"],audit_sink) for q in questions]
    return allocate(scores,budget)

def select_route(allocation,question,options):
    fingerprint=query_hash(question,options)
    matches=[r for r in allocation["routes"] if r["query_sha256"]==fingerprint]
    if len(matches)!=1:raise ValueError("The current question must appear exactly once in the FR batch")
    return matches[0]
