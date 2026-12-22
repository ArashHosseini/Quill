"""Read-only, bounded tail for one explicitly paired local Codex thread."""
from collections import Counter, deque
import json
import os
from pathlib import Path
import re
from uuid import UUID
from preview_data import ROOT, completed_changes, edit_event, opened_page, page_hint, saved_edits
from activity_details import Results
from companion_status import TurnStatus, interaction
from reactions import Reactions, chat_cue, progress_cue
from attention import terms


def find_thread(thread, root=None):
    """Match only the supplied UUID. Never default to the most recent session."""
    try:
        if str(UUID(thread)) != thread:
            return None
    except (ValueError, TypeError, AttributeError):
        return None
    root = root or Path(os.environ.get("CODEX_HOME", Path.home()/".codex"))/"sessions"
    matches = root.glob(f"????/??/??/rollout-*-{thread}.jsonl")
    return next((p for p in matches if p.is_file() and not p.is_symlink()
                 and p.resolve().is_relative_to(root.resolve())), None)


def tool_activity(name, args):
    """Classify a public call without displaying its command or results."""
    name = name.lower()
    if name in ("wait", "write_stdin", "functions.wait"):
        return None
    if "web" in name or "cua_repl" in name or name == "browser" or (
            name == "js" and ("cua." in args or ".goto(" in args)):
        return "Web"
    if "apply_patch" in name:
        return "Code"
    if "view_image" in name:
        return "Review"
    if name not in ("exec", "functions.exec", "exec_command", "shell", "shell_command"):
        return "Task"
    # In the desktop app a public function call can wrap several named tools.
    # Restrict detection to the dispatch line so source code in a patch cannot
    # trigger spurious activities. No evaluation or execution of the input.
    first = args[:1200].strip().splitlines()[:3]
    dispatch = next((s for s in first if not s.startswith("//")), "")
    if re.search(r'tools\.(?:web__run|mcp__.*browser)\s*\(', dispatch):
        return "Web"
    if "tools.apply_patch(" in dispatch or "*** Begin Patch" in args[:240]:
        return "Code"
    if "tools.view_image(" in dispatch or re.search(r"""load\(["']img["']\)""", dispatch):
        return "Review"
    if "tools.write_stdin(" in dispatch or re.search(r"""load\(["']poll["']\)""", dispatch):
        return None
    if re.search(r"(?i)\b(?:Set-Content|Add-Content|Out-File|New-Item|Remove-Item|Move-Item|Copy-Item|Rename-Item)\b",dispatch):
        return "Code"
    if re.search(r"(?i)\b(?:Get-Content|Get-ChildItem|Select-String|Get-Item|Get-Location|Resolve-Path)\b",dispatch):
        return "Files"
    if re.search(r"(?i)\b(?:Invoke-Pester|dotnet\s+test|vstest\.console)\b",dispatch):
        return "Tests"
    if "companion_run.py" in dispatch:
        return "Tests" if "--tests" in dispatch else "Run"
    if re.search(r'\b(?:tee|touch|mkdir|mv|cp) |\bsed -i\b|\bcat\s*>>?|\.write_text\(', dispatch) or ".write_text(" in args or re.search(r"""open\([^\n)]*,\s*['"][wa]""", args):
        return "Code"
    if re.search(r'\b(?:cat|sed|head|tail|less)\s', dispatch):
        return "Files"
    if re.search(r'\b(?:pytest|ctest|unittest|py_compile|compileall)\b|\b(?:check_|test_)\w+\.py|\b(?:npm|cargo) test\b', dispatch):
        return "Tests"
    if re.search(r'\b(?:cat|ls|find|rg|sed|head|tail|grep|pwd|wc|stat|less)\b|\bgit (?:diff|show|status)\b', dispatch):
        return "Files"
    return "Run"


def event_from_line(line, waiting=None, details=None):
    # Only paired public calls can receive output. Ignore non-public messages,
    # unrelated tools and background telemetry.
    if b'"response_item"' not in line[:130] and b'"event_msg"' not in line[:130]:
        return None
    if not any(key in line[:260] for key in EVENT_TYPES) and not (
            (waiting or (details and (details.calls or details.input_calls))) and b'call_output"' in line[:260]):
        return None
    try:
        event = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(event, dict) or not isinstance(event.get("payload"), dict):
        return None
    p = event["payload"]
    kind = p.get("type")
    if details and event.get("type") in ("response_item","event_msg"):
        signal = interaction(p,details)
        if signal:
            return signal
    if event.get("type") == "event_msg":
        if kind in ("item_completed","patch_apply_end") and details and not getattr(details,"summary_only",False):
            edits = saved_edits(completed_changes(p),details.root)
            if edits:
                return "Code",edits
        if details and kind in ("exec_command_output_delta", "exec_command_end"):
            return details.result(p.get("call_id"), p.get("chunk") or p.get("aggregated_output") or "",
                                  kind.endswith("delta"), p.get("exit_code"))
        if kind == "task_started":
            if details:
                details.reset()
            if waiting is not None:
                waiting.clear()
            return "Listening", ""
        if kind in ("task_complete", "task_completed"):
            message = p.get("last_agent_message")
            return "Done", message[:5000] if isinstance(message,str) else ""
        if kind == "turn_aborted":
            return "Stopped", ""
    elif event.get("type") == "response_item":
        if details and kind in ("custom_tool_call_output", "function_call_output"):
            result = details.result(p.get("call_id"), p.get("output"))
            if result:
                return result
        if (waiting and kind in ("custom_tool_call_output", "function_call_output")
                and isinstance(p.get("call_id"), str) and p["call_id"] in waiting):
            waiting.clear()
            url = opened_page(p.get("output"))
            if url:
                return "Resolved", url
        if kind == "message" and p.get("role") == "user" and not p.get("phase") and details:
            parts = p.get("content")
            if isinstance(parts, list):
                for part in reversed(parts):
                    if not isinstance(part, dict) or part.get("type") != "input_text":
                        continue
                    text = part.get("text")
                    if isinstance(text, str) and text.strip() and not text.lstrip().startswith("<"):
                        details.references = terms(text[:1800])
                        return "User", chat_cue(text[:1400])
        if kind == "message" and p.get("role") == "assistant":
            if p.get("phase") == "final_answer":
                parts = p.get("content")
                if isinstance(parts, list):
                    for part in parts:
                        if isinstance(part, dict) and part.get("type") == "output_text" and isinstance(part.get("text"),str):
                            return "Reply", part["text"][:5000]
                return "Reply", None
            if p.get("phase") == "commentary" and isinstance(p.get("content"), list):
                text = " ".join(c["text"] for c in p["content"] if isinstance(c, dict)
                                and c.get("type") == "output_text" and isinstance(c.get("text"), str))
                text = " ".join(text.split())
                if text and not text.startswith("::"):
                    return "Update", text[:2000]
        if kind in ("function_call", "custom_tool_call", "web_search_call"):
            args = p.get("input") or p.get("arguments") or ""
            args = args if isinstance(args, str) else ""
            action = tool_activity(str(p.get("name") or kind), args)
            wrapped = re.search(r"tools\.(mcp__\w+|[a-z_]+__[a-z_]+)\s*\(", args[:300]) if (
                p.get("name") in ("exec","functions.exec") and action=="Run") else None
            if action == "Task" or wrapped:
                # Tool name only. Never pass arbitrary arguments into the viewer.
                label = (wrapped[1] if wrapped else str(p.get("name") or "Task")).split("__")[-1]
                return "Task", re.sub(r"[^a-zA-Z0-9 -]", " ", label)[:54].strip() or "Task"
            if getattr(details,"summary_only",False) and action not in ("Tests","Run",None):
                return (action,"") if action else None
            if details:
                info = details.begin(p.get("call_id"), p.get("name"), action, args)
                if info:
                    return action, info
            if action == "Web":
                hint = page_hint(p, args)
                if waiting is not None:
                    waiting.clear()
                    if not hint and isinstance(p.get("call_id"), str) and re.search(r'\b(open|click|find)\b', args):
                        waiting.add(p["call_id"])
                return action, hint
            if action == "Code":
                return action, edit_event(args,details.root if details else ROOT)
            if action:
                return action, ""
    return None


EVENT_TYPES = tuple(f'"{k}"'.encode() for k in (
    "message", "custom_tool_call", "function_call", "web_search_call",
    "task_started", "task_complete", "task_completed", "turn_aborted", "item_completed", "patch_apply_end",
    "exec_command_output_delta", "exec_command_end","request_user_input","user_input_requested",
    "exec_approval_request","apply_patch_approval_request","request_permissions","approval_requested",
    "user_input_response","user_input_received","exec_approval_response","apply_patch_approval_response",
    "approval_resolved","permissions_response"))


class Activity:
    """Keep the caption, recent categories and safe preview destinations."""
    def __init__(self):
        self.state = "Ready"
        self.progress = ""
        self.counts = Counter()
        self.revision = 0
        self.request = 0
        self.previews = deque(maxlen=32)
        self.history = deque(maxlen=32)
        self.references = frozenset()
        self.reactions = Reactions()
        self.status = TurnStatus()
        self.moments = deque(maxlen=5)

    def remember_target(self):
        target = self.reactions.current.target
        if target and (not self.moments or self.moments[-1] != target):
            self.moments.append(target)

    def accept(self, action, text):
        self.status.observe(action,text)
        if action in ("Ask","Delivered","Answered","Plan"):
            self.revision += 1
            return
        if action=="Reply" and isinstance(text,str):
            text = progress_cue(text[:1500])
        if action == "Detail":
            self.revision += 1
            self.previews.append((self.revision, *text))
            if self.state not in ("Reply","Done","Stopped") and self.reactions.result(*text):
                self.state = text[0]
                self.remember_target()
            return
        if action == "Resolved":
            self.revision += 1
            self.previews.append((self.revision, "Web", text))
            return
        if action == "Listening":
            self.request += 1
            self.history.extend(self.previews)
            self.previews.clear()
            self.references = frozenset()
            self.counts.clear()
            self.moments.clear()
            self.progress = ""
        self.reactions.begin(action, text)
        if action == "User":
            if self.moments and self.moments[-1] == "New request":
                self.moments.pop()
            action = "Listening"
        self.remember_target()
        if action == "Update":
            self.progress = text
        if action not in ("Ready","Listening","Update","Done","Reply","Stopped"):
            self.previews.append((self.revision+1, action, text))
            self.counts[action] += 1
        self.state = action
        self.revision += 1


class ChatFeed:
    """Poll append-only rows, keeping partial lines until the next complete write."""
    limit = 128 * 1024
    budget = 512 * 1024

    def __init__(self, path, *, summary_only=False):
        self.path = path
        self.key = None
        self.offset = 0
        self.partial = b""
        self.skipping = False
        self.activity = Activity()
        self.waiting = set()
        self.details = Results()
        self.details.summary_only = summary_only
        self.connected = False
        self.dismissed = deque(maxlen=64)
        self.origins = {}

    def dismiss_request(self):
        status = self.activity.status
        if status.request:
            key = status.request.key
            if key in self.origins:
                self.dismissed.append(self.origins.pop(key))
            status.pending.pop(key)
            self.activity.revision += 1

    def poll(self):
        if not self.path:
            return
        try:
            with self.path.open("rb") as stream:
                stat = os.fstat(stream.fileno())
                key = stat.st_dev, stat.st_ino
                if self.key != key or stat.st_size < self.offset:
                    self.key = key
                    self.offset = max(0, stat.st_size - 4*self.budget)
                    self.skipping = self.offset > 0
                    self.partial = b""
                    self.activity = Activity()
                    self.origins.clear()
                    self.waiting.clear()
                    self.details.reset()
                stream.seek(self.offset)
                data = stream.read(self.budget)
                self.offset = stream.tell()
            self.connected = True
        except OSError:
            self.connected = False
            return
        if not data:
            return
        pos = self.offset-len(data)-len(self.partial)
        rows = (self.partial + data).split(b"\n")
        self.partial = rows.pop()
        for row in rows:
            pos += len(row)+1
            if self.skipping:
                self.skipping = False
            elif len(row) <= self.row_limit(row):
                action = event_from_line(row, self.waiting, self.details)
                if action:
                    pending = self.activity.status.pending
                    prior = pending.copy() if pending else {}
                    self.activity.accept(*action)
                    # Remember only file identity and byte position across chat
                    # swaps. Repeating the question in a new row still alerts.
                    pending = self.activity.status.pending
                    if pending or prior:
                        for k in prior.keys()-pending.keys():
                            self.origins.pop(k,None)
                        for k,request in tuple(pending.items()):
                            if prior.get(k) is not request:
                                if (self.key,pos) in self.dismissed:
                                    pending.pop(k)
                                else:
                                    self.origins[k] = (self.key,pos)
                    if action[0] == "User":
                        self.activity.references = self.details.references
                        self.details.references = frozenset()
                    if self.details.summary_only:
                        self.activity.previews.clear()
                        self.activity.references = frozenset()
        if len(self.partial) > self.row_limit(self.partial):
            self.skipping = True
        if self.skipping:
            self.partial = b""

    def row_limit(self, row):
        if not self.details.summary_only and b'call_output"' in row[:260]:
            for cid in self.details.calls:
                # Any correlated wrapper can return a raster preview. Never
                # enlarge the limit for unrelated results or messages.
                if cid.encode() in row[:512]:
                    return 12*1024*1024
        return self.limit
