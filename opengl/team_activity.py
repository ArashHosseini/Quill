"""Public collaboration records and the explicit goal of the selected Codex chat."""
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
import json
import re
import sqlite3
from time import monotonic
from uuid import UUID

from activity_details import clean


def caption(value):
    if not isinstance(value, str):
        return ""
    text = clean(value[:1600])
    text = re.sub(r"(?:/(?:home|Users|run/media|tmp|mnt)/|[A-Za-z]:[\\/])\S+", "[local path]", text)
    return " ".join(text.split())[:400]


def identifier(value):
    return value if isinstance(value, str) and 0 < len(value) <= 256 else ""


def object_value(value):
    if isinstance(value, str) and len(value) <= 262144:
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return {}
    return value if isinstance(value, dict) else {}


STATES = {"pending_init":"Starting", "pendingInit":"Starting", "running":"Running",
          "interrupted":"Interrupted", "completed":"Completed", "errored":"Failed",
          "failed":"Failed", "shutdown":"Closed", "not_found":"Unavailable",
          "notFound":"Unavailable"}


def state(value):
    # Completed and errored variants can carry arbitrary prose. Only use their tag.
    if isinstance(value, dict):
        value = next(iter(value), "")
    return STATES.get(value, "") if isinstance(value, str) else ""


@dataclass(frozen=True)
class Member:
    key: str
    name: str = ""
    task: str = ""
    status: str = ""
    path: str = ""


@dataclass(frozen=True)
class TeamEvent:
    call: str = ""
    members: tuple = ()
    # None means this event does not start a wait. An empty tuple means ANY update.
    waiting: tuple | None = None
    ended: bool = False
    timeout: bool = False
    boundary: bool = False
    spawned: bool = False


def targets(values):
    if isinstance(values, str):
        values = [values]
    return tuple(dict.fromkeys(v for v in values if identifier(v))) if isinstance(values,list) else ()


class TeamDecoder:
    """Lives on the outline worker and only pairs results with recognized public calls."""
    def __init__(self):
        self.calls = {}
        self.parent = ""
        self.goal = None
        self.next_goal = 0.

    def goal_for(self, path):
        if monotonic() < self.next_goal:
            return self.goal
        self.next_goal = monotonic()+1.
        # The paired path has already been resolved by find_thread. Derive its
        # home from that path, so alternate profiles and tests stay isolated.
        if len(path.parents)<5 or path.parents[3].name!="sessions":
            return None
        uid = path.stem[-36:]
        try:
            if str(UUID(uid)) != uid:
                return None
            home = path.parents[4]
            dbs = sorted(home.glob("goals_*.sqlite"),key=lambda p:p.stat().st_mtime,reverse=True)
            if not dbs:
                dbs = sorted(home.glob("state_*.sqlite"),key=lambda p:p.stat().st_mtime,reverse=True)
            for dbfile in dbs:
                if dbfile.is_symlink() or not dbfile.is_file():
                    continue
                with closing(sqlite3.connect(dbfile.as_uri()+"?mode=ro",uri=True,timeout=.05)) as db:
                    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='thread_goals'").fetchone():
                        continue
                    row = db.execute("SELECT objective,status FROM thread_goals WHERE thread_id=?",(uid,)).fetchone()
                allowed = ("active","paused","blocked","usage_limited","budget_limited","complete")
                status = row[1].replace("_"," ") if row and row[1] in allowed else "set"
                self.goal = (caption(row[0]),status) if row else None
                break
            else:
                self.goal = None
        except (ValueError,OSError,sqlite3.Error):
            pass
        return self.goal

    def decode(self, record):
        if not isinstance(record,dict):
            return None
        p = record.get("payload")
        if not isinstance(p,dict):
            return None
        kind = p.get("type")
        if record.get("type") == "event_msg":
            if kind in ("task_started","turn_aborted","task_complete","task_completed"):
                self.calls.clear()
                return TeamEvent(boundary=True)
            item = p.get("item") if kind in ("item_started","item_completed") else p
            if not isinstance(item,dict):
                return None
            sender = identifier(item.get("sender_thread_id"))
            if self.parent and sender and sender != self.parent:
                return None
            if item.get("type") in ("SubAgentActivity","sub_agent_activity"):
                status = {"started":"Running","completed":"Completed","interrupted":"Interrupted"}.get(identifier(item.get("kind")))
                key = identifier(item.get("agent_thread_id"))
                if key and status:
                    return TeamEvent(members=(Member(key,status=status,path=identifier(item.get("agent_path"))),))
            if item.get("type") == "CollabAgentToolCall":
                return self.typed_call(item,kind)
            if isinstance(kind,str) and kind.startswith("collab_"):
                return self.legacy_event(p)
        if record.get("type") != "response_item":
            return None
        call = identifier(p.get("call_id"))
        if not call:
            return None
        if kind == "function_call":
            return self.begin(call,p)
        if kind == "function_call_output" and call in self.calls:
            tool,args = self.calls.pop(call)
            output = p.get("output")
            if isinstance(output,list) and len(output)==1 and isinstance(output[0],dict):
                if output[0].get("type") == "input_text":
                    output = output[0].get("text")
            return self.finish(call,tool,args,object_value(output))
        return None

    def begin(self,call,p):
        name = p.get("name")
        if not isinstance(name,str):
            return None
        prefix,_,tool = name.rpartition(".")
        namespace = p.get("namespace") or prefix
        if namespace not in ("","functions","collaboration","multi_agent","multi_agent_v1","multi_agent_v2"):
            return None
        args = object_value(p.get("arguments"))
        if tool=="wait" and namespace in ("","functions") and not ("ids" in args or "targets" in args):
            return None
        if tool not in ("spawn_agent","followup_task","send_input","wait_agent","wait","list_agents",
                        "resume_agent","close_agent","interrupt_agent"):
            return None
        ids = targets(args.get("targets") or args.get("ids") or args.get("target") or args.get("id"))
        task = args.get("message")
        if not task and isinstance(args.get("items"),list):
            task = " ".join(i["text"] for i in args["items"] if isinstance(i,dict)
                            and i.get("type")=="text" and isinstance(i.get("text"),str))
        self.calls[call] = tool,(ids,caption(task),identifier(args.get("task_name")))
        if tool in ("wait","wait_agent"):
            return TeamEvent(call,waiting=ids)
        return None

    def finish(self,call,tool,args,out):
        ids,task,hint = args
        if tool in ("wait","wait_agent"):
            states = object_value(out.get("status"))
            members = tuple(Member(k,status=state(v)) for k,v in states.items() if identifier(k))
            return TeamEvent(call,members,ended=True,timeout=out.get("timed_out") is True)
        if not out or out.get("error"):
            return None
        if tool == "spawn_agent":
            path = identifier(out.get("task_name"))
            key = identifier(out.get("agent_id")) or path
            if key:
                return TeamEvent(call,(Member(key,caption(out.get("nickname")),task,state(out.get("status")),path or hint),),spawned=True)
        if tool == "list_agents" and isinstance(out.get("agents"),list):
            members = tuple(Member(a["agent_name"],status=state(a.get("agent_status")))
                            for a in out["agents"] if isinstance(a,dict) and identifier(a.get("agent_name")))
            return TeamEvent(call,members)
        if tool == "close_agent" and "previous_status" in out:
            return TeamEvent(call,tuple(Member(k,status="Closed") for k in ids))
        if tool == "resume_agent" and state(out.get("status")):
            return TeamEvent(call,tuple(Member(k,status=state(out["status"])) for k in ids))
        if tool in ("followup_task","send_input"):
            return TeamEvent(call,tuple(Member(k,task=task) for k in ids))
        return None

    @staticmethod
    def typed_call(item,phase):
        call = identifier(item.get("id"))
        tool = item.get("tool")
        if not call or not isinstance(tool,str):
            return None
        ids = targets(item.get("receiver_thread_ids"))
        states = object_value(item.get("agents_states"))
        agents = item.get("receiver_agents")
        refs = {a["thread_id"]:caption(a.get("agent_nickname") or a.get("agent_role"))
                for a in (agents if isinstance(agents,list) else []) if isinstance(a,dict) and identifier(a.get("thread_id"))}
        task = caption(item.get("prompt")) if tool in ("spawn_agent","followup_task","send_input") else ""
        if item.get("status") in ("failed","interrupted") or phase=="item_started":
            task = ""
        members = tuple(Member(k,refs.get(k,""),task,state(states.get(k))) for k in
                        dict.fromkeys((*ids,*refs,*states)) if identifier(k))
        wait = tool in ("wait","wait_agent")
        return TeamEvent(call,members,waiting=ids if wait and phase=="item_started" else None,
                         ended=wait and phase=="item_completed",
                         spawned=tool=="spawn_agent" and phase=="item_completed")

    @staticmethod
    def legacy_event(p):
        kind = p["type"]
        call = identifier(p.get("call_id"))
        if kind.startswith("collab_waiting_"):
            begin = kind=="collab_waiting_begin"
            ids = targets(p.get("receiver_thread_ids"))
            states = object_value(p.get("statuses"))
            refs = p.get("receiver_agents" if begin else "agent_statuses")
            refs = {a["thread_id"]:a for a in refs if isinstance(a,dict) and identifier(a.get("thread_id"))} if isinstance(refs,list) else {}
            members = tuple(Member(k,caption(refs.get(k,{}).get("agent_nickname")),
                                   status=state(refs.get(k,{}).get("status") or states.get(k)))
                            for k in dict.fromkeys((*ids,*refs,*states)) if identifier(k))
            return TeamEvent(call,members,(ids or tuple(refs)) if begin else None,ended=not begin)
        prefix = "new" if kind=="collab_agent_spawn_end" else "receiver"
        key = identifier(p.get(prefix+"_thread_id"))
        if kind.endswith("_end") and key:
            task = caption(p.get("prompt")) if "spawn" in kind or "interaction" in kind else ""
            status = state(p.get("status"))
            if kind=="collab_close_end" and status not in ("Failed","Unavailable"):
                status = "Closed"
            return TeamEvent(call,(Member(key,caption(p.get(prefix+"_agent_nickname")),task,status),),
                             spawned=kind=="collab_agent_spawn_end")
        return None


@dataclass
class Agent:
    alias: str
    name: str = ""
    task: str = ""
    status: str = ""


class TeamState:
    def __init__(self):
        self.agents = {}
        self.keys = {}
        self.next_alias = 1
        self.waits = {}
        self.spawn_calls = {}
        self.goal = None

    def agent(self,key,path=""):
        # V2 names agents by canonical task path in tool results and by UUID
        # in lifecycle events. Resolve both to one graph node.
        if re.fullmatch(r"[a-z][a-z0-9_]*",key):
            key = "/root/"+key
        if re.fullmatch(r"[a-z][a-z0-9_]*",path):
            path = "/root/"+path
        handle = self.keys.get(key) or self.keys.get(path)
        other = self.keys.get(path)
        if other and other != handle:
            old = self.agents.pop(other)
            current = self.agents[handle]
            current.name = current.name or old.name
            current.task = current.task or old.task
            current.status = current.status or old.status
            self.keys.update({k:handle for k,v in self.keys.items() if v==other})
        if not handle:
            handle = key
            self.agents[handle] = Agent(f"Agent {self.next_alias}")
            self.next_alias += 1
        self.keys[key] = handle
        if path:
            self.keys[path] = handle
        a = self.agents[handle]
        display = path or key
        if not a.name and re.fullmatch(r"/?root(?:/[\w-]+)+",display):
            a.name = display.rsplit("/",1)[-1]
        return a

    def agent_labels(self,private):
        if private:
            return {a.alias:a.alias for a in self.agents.values()}
        counts = Counter(a.name or a.alias for a in self.agents.values())
        return {a.alias: f"{a.name} ({a.alias})" if a.name and counts[a.name]>1 else a.name or a.alias
                for a in self.agents.values()}

    def wait_label(self,ids,private):
        if not ids:
            return "any subagent update"
        aliases = dict.fromkeys(self.agent(key).alias for key in ids)
        labels = self.agent_labels(private)
        return ", ".join(labels[alias] for alias in aliases)

    def apply(self,event):
        changes = []
        if event.boundary:
            self.waits.clear()
            return changes
        for member in event.members:
            if member.key=="/root":
                continue
            previous = self.spawn_calls.get(event.call) if event.spawned and event.call else None
            if previous and previous != member.key:
                self.agent(member.key,previous)
            a = self.agent(member.key,member.path)
            if event.spawned and event.call:
                self.spawn_calls[event.call] = member.key
            before = (a.name,a.task,a.status)
            a.name = member.name or a.name
            a.task = member.task or a.task
            a.status = member.status or a.status
            if before != (a.name,a.task,a.status):
                text = a.task if a.task and a.task != before[1] else a.status or "Assigned"
                changes.append(((a.name or a.alias)+" · "+text,a.alias+" · "+(a.status or "Assigned")))
        if event.waiting is not None and self.waits.get(event.call)!=event.waiting:
            self.waits[event.call] = event.waiting
            changes.append(tuple("Main waiting for "+self.wait_label(event.waiting,priv) for priv in (False,True)))
        if event.ended and event.call in self.waits:
            ids = self.waits.pop(event.call)
            label = "Wait timed out · " if event.timeout else "Wait ended · "
            changes.append(tuple(label+self.wait_label(ids,priv) for priv in (False,True)))
        return changes

    def summary(self,private):
        rows = []
        if self.goal:
            objective,status = self.goal
            rows.append("Goal · "+status+("" if private else " · "+objective))
        for ids in dict.fromkeys(self.waits.values()):
            rows.append("Main waiting for "+self.wait_label(ids,private))
            if not ids:
                open_agents = [key for key,agent in self.agents.items()
                               if agent.status in ("Starting","Running") or
                               (agent.task and not agent.status)]
                if open_agents:
                    rows.append("Open assignments · "+self.wait_label(open_agents,private))
        labels = self.agent_labels(private)
        for a in self.agents.values():
            label = labels[a.alias]+" · "+(a.status or "Assigned")
            if a.task and not private:
                label += " · "+a.task
            rows.append(label)
        return rows
