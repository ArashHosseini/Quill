"""Small, local record of user-facing requests, reported progress and outcomes."""
from collections import OrderedDict, deque
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from time import monotonic
from urllib.parse import urlsplit

from activity_details import clean
from reactions import verdict


@dataclass(frozen=True)
class Request:
    key: str
    question: str
    kind: str = "Input requested"
    # Measure time since the viewer first saw this request. A chat may
    # already have been waiting before its local feed was connected.
    seen_at: float = field(default_factory=monotonic, compare=False, repr=False)

    def elapsed_seconds(self, now):
        return max(0, int(now - self.seen_at))


def plain(value, limit=420):
    if not isinstance(value, str):
        return ""
    text = " ".join(clean(value[:4000]).split())
    return text if len(text)<=limit else text[:limit-1].rstrip()+"…"


def decode(value):
    if isinstance(value,dict):
        return value
    if isinstance(value,str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed,dict):
                return parsed
        except (ValueError, RecursionError):
            pass
    return {}


def direct_request(text):
    """Only direct requests in an assistant message. Never classify tool output."""
    text = re.sub(r"```.*?(?:```|$)", "", text[:5000], flags=re.S)
    for line in reversed(re.split(r"(?<=[.!?])\s+|\n+",text)):
        line = line.strip(" *\t")
        if not line or len(line)>600:
            continue
        if re.match(r"(?i)^(?:i (?:still )?need (?:you to|your (?:approval|confirmation|input|decision))|"
                    r"please (?:confirm|choose|select|attach|upload|provide|approve|tell me|share)\b|"
                    r"(?:can|could|would) you (?:please )?(?:confirm|choose|select|attach|upload|provide|approve|tell me|share)\b)",line):
            return plain(line)
        if line.endswith("?") and re.match(r"(?i)^(?:which |what (?:file|path|version|name|option|format) |"
                                           r"should I |do you (?:prefer|approve|want me to) |where should I )",line):
            return plain(line)
    return ""


def questions(data):
    parts = []
    items = data.get("questions")
    if isinstance(items,list):
        for item in items[:6]:
            if isinstance(item,dict):
                title = plain(item.get("question") or item.get("title"))
                if title:
                    parts.append(title)
    return "\n".join(parts) or plain(data.get("question") or data.get("message"))


def interaction(p, details):
    """Only explicitly named events can raise approval alerts. A flag is insufficient."""
    kind = p.get("type")
    key = str(p.get("call_id") or p.get("request_id") or p.get("id") or "")
    if kind in ("request_user_input","user_input_requested","exec_approval_request",
                "apply_patch_approval_request","request_permissions","approval_requested"):
        if "input" in kind:
            return "Ask",Request(key or "question",questions(p) or "Codex has a question for you.")
        return "Ask",Request(key or "approval",plain(p.get("reason") or p.get("justification"))
                             or "Review the requested permission in Codex.","Approval requested")
    if kind in ("user_input_response","user_input_received","exec_approval_response",
                "apply_patch_approval_response","approval_resolved","permissions_response"):
        return "Answered",(key or ("question" if "input" in kind else "approval"),)
    if kind=="message" and p.get("role")=="user" and isinstance(p.get("content"),list):
        for part in p["content"]:
            if not isinstance(part,dict) or part.get("type")!="input_text":
                continue
            text = part.get("text")
            if isinstance(text,str) and text.lstrip().startswith("<send_user_message_question_reply>"):
                ids = re.findall(r'\bcall_[\w-]+', text[:6000])
                return "Answered",tuple(ids or ["question"])
    if kind in ("function_call_output","custom_tool_call_output") and key in details.input_calls:
        prompt_key,async_request = details.input_calls.pop(key)
        output = p.get("output")
        header = output[0].get("text") if isinstance(output,list) and output and isinstance(output[0],dict) else output
        cell = re.match(r"Script running with cell ID[ :]+(\d+)",header) if isinstance(header,str) else None
        if cell:
            details.input_calls["cell:"+cell[1]] = prompt_key,async_request
            return "Delivered",prompt_key
        result = decode(output)
        if async_request and result.get("accepted") is not False and "answers" not in result:
            return "Delivered",prompt_key
        return "Answered",(prompt_key,)
    if kind not in ("function_call","custom_tool_call"):
        return None
    name = str(p.get("name","")).rsplit(".",1)[-1]
    raw = p.get("arguments") or p.get("input")
    if name=="wait" and details.input_calls:
        cell = "cell:"+str(decode(raw).get("cell_id",""))
        if key and cell in details.input_calls:
            details.input_calls[key] = details.input_calls.pop(cell)
            return "Delivered",key
    if name=="message_user__request_user_input":
        name = "request_user_input"
    elif name=="exec" and isinstance(raw,str):
        # A Plan-mode form can be the top-level call in a JS tool wrapper.
        # Accept a literal invocation only, never evaluate the source.
        match = re.match(r"\s*(?:text\(\s*|(?:let|const|var)\s+\w+\s*=\s*)?await\s+"
                         r"tools\.message_user__request_user_input\s*\(\s*",raw)
        if not match:
            return None
        name = "request_user_input"
        try:
            raw,_ = json.JSONDecoder().raw_decode(raw[match.end():])
        except (ValueError, RecursionError):
            raw = {}
    if name not in ("request_user_input","request_user_input_async","send_message_to_user_async",
                    "request_permissions","update_plan"):
        return None
    data = decode(raw)
    if name=="update_plan":
        steps = data.get("plan")
        plan = []
        if isinstance(steps,list):
            for row in steps[:32]:
                if isinstance(row,dict) and row.get("status") in ("pending","in_progress","completed"):
                    label = plain(row.get("step"),180)
                    if label:
                        plan.append((row["status"],label))
        return "Plan",(tuple(plan),plain(data.get("explanation")))
    if name=="send_message_to_user_async":
        message = plain(data.get("message"),1200)
        prompt = direct_request(message)
        return ("Ask",Request("message",prompt)) if prompt else ("Update",message)
    if key:
        details.input_calls[key] = key,name.endswith("_async")
    if name=="request_permissions":
        return "Ask",Request(key or "approval",plain(data.get("justification"))
                             or "Review the requested permission in Codex.","Approval requested")
    return "Ask",Request(key or "question",questions(data) or "Codex has a question for you.")


ACTIVITY = {
    "Ready":"Ready for a request", "Listening":"Reading your request", "Update":"Progress update",
    "Web":"Checking a web source", "Code":"Editing code", "Files":"Inspecting files",
    "Review":"Reviewing an image", "Tests":"Running checks", "Run":"Running a command",
    "Reply":"Preparing the reply", "Done":"Reply sent", "Stopped":"Request interrupted",
    "Task":"Working", "Plan":"Planning the next steps",
}


def describe(action, data):
    label = ""
    if action=="Web" and isinstance(data,str) and data.startswith("https://"):
        try:
            label = urlsplit(data).hostname or ""
        except ValueError:
            pass
    elif action=="Task":
        label = plain(data,65)
    elif action in ("Files","Review","Run","Tests","Code") and getattr(data,"status","")!="Hidden":
        paths = getattr(data,"paths",data if isinstance(data,tuple) else ())
        if paths:
            label = Path(paths[0]).name
            if len(paths)>1:
                label += f"  +{len(paths)-1}"
        else:
            label = plain(getattr(data,"label",""),75)
    return ACTIVITY.get(action,"Working")+("  ·  "+label if label else "")


class TurnStatus:
    """One bounded summary per chat. No hidden model text or raw user replies."""
    def __init__(self):
        self.pending = OrderedDict()
        self.plan = ()
        self.explanation = ""
        self.now = ACTIVITY["Ready"]
        self.events = deque(maxlen=32)
        self.evidence = ""
        self.level = ""
        self.result = ""
        self.jobs = {}

    @property
    def request(self):
        return next(iter(self.pending.values()),None)

    @property
    def step(self):
        return next((text for state,text in self.plan if state=="in_progress"),"")

    @property
    def progress(self):
        if not self.plan:
            return ""
        done = sum(state=="completed" for state,_ in self.plan)
        return f"{done}/{len(self.plan)} steps done"

    def record(self, message):
        if message and (not self.events or self.events[-1]!=message):
            self.events.append(message)

    def report(self, text, final=False):
        if final:
            self.result = plain(text,650)
        question = direct_request(text)
        if question:
            self.pending["message"] = Request("message",question,"Reply requested")
        elif final:
            self.pending.pop("message",None)

    def observe(self, action, data):
        if action=="Listening":
            self.__init__()
        if action=="Ask":
            # Repeated delivery of the same form keeps its original clock.
            if self.pending.get(data.key) != data:
                self.pending[data.key] = data
            self.record(data.kind)
            return
        if action=="Answered":
            for key in data:
                self.pending.pop(key,None)
            return
        if action=="Plan":
            self.plan,self.explanation = data
            self.now = self.step or ACTIVITY["Plan"]
            self.record(self.now)
            return
        if action=="User":
            # A follow-up during a turn can be unrelated to an input form.
            self.pending.pop("message",None)
            action = "Listening"
        if action=="Stopped":
            self.pending.clear()
        if action=="Update":
            self.report(data)
        if action=="Reply" and isinstance(data,str):
            self.report(data,True)
        if action=="Done" and isinstance(data,str) and data and not self.result:
            self.report(data,True)
        if action=="Detail":
            category,item = data
            if item.status in ("Hidden","Reading","Running","Loading"):
                return
            if category in ("Tests","Run"):
                outcome = verdict(category,item)
                title = "Checks" if category=="Tests" else "Command"
                subject = plain(item.label,60)
                code = item.status if item.status.startswith("Exit ") else ""
                if outcome=="success":
                    result = "passed" if category=="Tests" else "succeeded"
                    level = "passed"
                elif outcome in ("failure","timeout","crash","stopped"):
                    result = {"timeout":"timed out","crash":"crashed","stopped":"stopped"}.get(outcome,"failed")
                    level = "failed"
                else:
                    result = "ran no tests" if outcome=="empty" else "returned without a verified result"
                    level = "unknown"
                self.evidence = "  ·  ".join(s for s in (title+" "+result,subject,code) if s)
                self.level = level
                self.record(self.evidence)
                if self.jobs.get(category)==item.id:
                    self.now = title+" "+result+("  ·  "+subject if subject else "")
            elif category in ("Review","Files"):
                if self.jobs.get(category)==item.id:
                    failed = item.status=="Unavailable" or (item.status.startswith("Exit ") and item.status!="Exit 0")
                    self.now = self.now.replace("Inspecting files","File check failed" if failed else "File check returned")
                    self.now = self.now.replace("Reviewing an image","Image unavailable" if failed else "Image reviewed")
                    self.record(self.now)
            return
        if action not in ACTIVITY:
            return
        self.now = describe(action,data)
        self.jobs.clear()
        if hasattr(data,"id"):
            self.jobs[action] = data.id
        if action in ("Run","Tests") and getattr(data,"status","")!="Hidden":
            self.level = "pending"
            self.evidence = "Awaiting a result"
        self.record(plain(data,240) if action=="Update" else self.now)
