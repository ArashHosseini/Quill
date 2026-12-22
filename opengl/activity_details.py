"""Public file, image and shell results correlated to calls in the paired request."""
from collections import OrderedDict
from dataclasses import dataclass
import json
from pathlib import Path
import re

from preview_data import ROOT, SENSITIVE, allowed, portable_path, relative_name


@dataclass
class Detail:
    id: str
    label: str
    text: str = ""
    status: str = ""
    images: tuple = ()
    paths: tuple = ()
    focus: tuple = ()
    mirrored: bool = False
    image_paths: tuple = ()
    edit_output: bool = False


def clean(text):
    """Bound the terminal and remove ANSI controls and common credential values."""
    text = text[-32000:]
    text = re.sub(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*\x07)", "", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\0-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]", "", text)
    if "PRIVATE KEY-----" in text:
        return "[Private key omitted]"
    text = re.sub(r"(?i)\b(?:sk-[a-z0-9_-]{12,}|gh[pousr]_[a-z0-9_]{12,}|AKIA[A-Z0-9]{16})", "[redacted]", text)
    text = re.sub(r"(https?://)[^/\s]+:[^/\s]+@", r"\1[redacted]@", text)
    return re.sub(r"(?im)^.*(?:password|passwd|secret|token|api[_-]?key|authorization|cookie|bearer)\b[\"']?\s*(?:[:=]|\s).*$",
                  "[Sensitive line omitted]", text)


def filenames(args, image=False, root=ROOT):
    """Use literal project paths only. Shell variables and substitutions never execute."""
    if not image and re.search(r"(?i)\b(?:Get-Content|Get-Item|Select-String)\b",args):
        try:
            payload = json.loads(args)
        except (ValueError,RecursionError):
            payload = None
        if isinstance(payload,dict):
            cmd = payload.get("command",payload.get("cmd"))
            if isinstance(cmd,str):
                args = cmd
        quoted = re.findall(r"""(?i)\b(?:Get-Content|Get-Item|Select-String)\s+(?:-(?:LiteralPath|Path)\s+)?['"]([^'"]+)['"]""",args[:5000])
        if quoted:
            names = (relative_name(raw,root) for raw in quoted)
            return tuple(dict.fromkeys(name for name in names if name))[:12]
    args = portable_path(args[:5000]).replace("//","/")
    if root is not None:
        args = args.replace(portable_path(root)+"/", "")
    brace = re.compile(r"([\w./-]*)\{([\w.-]+(?:,[\w.-]+)+)\}([\w./-]*)")
    args = brace.sub(lambda m: " ".join(m[1]+part+m[3] for part in m[2].split(",")[:12]), args)
    found = []
    for match in re.finditer(r"""(?<![\w./-])([\w./-]+\.\w{1,8})(?![\w./-])""", args):
        path = Path(match[1])
        if image:
            if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
                continue
            # Distinguish project images with identical basenames. Avoid
            # exposing directories outside the project in preview titles.
            name = path.name if path.anchor or any(p.startswith(".") for p in path.parts) else path.as_posix()
        else:
            name = path.as_posix()
            if not allowed(name):
                continue
        if name not in found:
            found.append(name)
    return tuple(found[:12])


def line_range(args):
    match = re.search(r"\b(\d{1,6})(?:,(\d{1,6}))?p\b", args)
    if match:
        return int(match[1]), int(match[2] or match[1])
    match = re.search(r"\b(head|tail)\s+-(?:n\s*)?(\d{1,6})", args)
    if match:
        return (1, int(match[2])) if match[1] == "head" else (-int(match[2]), 0)
    return ()


def result_text(output):
    if isinstance(output, list):
        # A wrapper may return several independent command envelopes alongside
        # plain text or images. Decode each envelope before combining the text.
        parts = [result_text(c.get("text")) for c in output if isinstance(c,dict)
                 and c.get("type") in ("text","input_text","output_text") and isinstance(c.get("text"),str)]
        codes = [code for _,code,_ in parts if isinstance(code,int)]
        session = next((sid for _,_,sid in reversed(parts) if sid is not None),None)
        code = next((c for c in codes if c),0 if codes else None)
        return clean("\n".join(text for text,_,_ in parts if text)), code, session
    if not isinstance(output, str):
        return "", None, None
    if output.startswith(("Script completed", "Script running", "Chunk ID:", "Wall time:")):
        prefix, sep, body = output.partition("Output:\n")
        if sep:
            output = body if not body.startswith("\n") else body[1:]
        else:
            prefix = ""
    else:
        prefix = ""
    if output.lstrip().startswith("{"):
        try:
            result = json.loads(output)
            if isinstance(result, dict) and isinstance(result.get("output"), str) and any(
                    k in result for k in ("chunk_id", "exit_code", "session_id", "wall_time_seconds")):
                return clean(result["output"]), result.get("exit_code"), result.get("session_id")
        except (ValueError, RecursionError):
            pass
    exit_match = re.search(r"(?i)(?:exited with code|exit code:)\s*(-?\d+)", prefix)
    session_match = re.search(r"(?i)session id\s*(\d+)", prefix)
    return clean(output), int(exit_match[1]) if exit_match else None, session_match[1] if session_match else None


class Results:
    def __init__(self, root=ROOT):
        self.root = root
        self.input_calls = {}
        self.calls = OrderedDict()
        self.sessions = OrderedDict()
        self.cells = OrderedDict()
        self.streaming = set()

    def reset(self):
        self.input_calls.clear()
        self.calls.clear()
        self.sessions.clear()
        self.cells.clear()
        self.streaming.clear()

    def begin(self, cid, name, action, args):
        if not isinstance(cid, str) or not cid:
            return None
        dispatch = args[:1600]
        if name in ("functions.wait","wait"):
            cell = re.search(r"""\bcell_id["']?\s*:\s*["']?(\d+)""",dispatch)
            if cell and cell[1] in self.cells:
                self.calls[cid] = self.cells.pop(cell[1])
            return None
        if name=="write_stdin" or re.search(r"""tools\.write_stdin\(|load\(["']poll["']\)""", dispatch[:180]):
            match = re.search(r"""(?:session_id["']?\s*:\s*|poll["']\)\)\()(\d+)""", dispatch)
            if match and match[1] in self.sessions:
                self.calls[cid] = self.sessions[match[1]]
            return None
        if action not in ("Files", "Review", "Run", "Tests", "Code"):
            return None
        # Helpers are defined per thread and have arbitrary names. Match the
        # public call ID, never execute a helper or read its stored definition.
        helper = re.search(r"""eval\s*\(\s*load\s*\(\s*["']([\w.-]{1,60})["']\s*\)\s*\)""",args)
        shell = re.search(r"tools\.exec_command\s*\(",args)
        if action=="Code" and not (helper or shell):
            return None
        if name in ("exec","functions.exec") and action!="Review" and not (helper or shell):
            return None
        if SENSITIVE.search(args) or re.search(r"""(?i)(?:\.codex/|\.ssh/|\.aws/|\.env\b|\bprintenv\b|\b(?:env|set|export)\s*(?:[|;\n'"`]|$)|\b(?:password|credentials|private_key)\b)""", portable_path(args)):
            return Detail(cid, action, status="Hidden", text="Sensitive command output omitted.") if action!="Code" else None
        if action == "Review":
            paths = filenames(dispatch, image=True, root=self.root)
            detail = Detail(cid, paths[0] if paths else "Image", status="Loading", paths=paths)
        else:
            paths = filenames(dispatch, root=self.root)
            label = next((Path(p).name for p in paths if action != "Files" and not p.endswith("companion_run.py")), "")
            if not label:
                match = re.search(r'\b(rg|grep|ls|find|pwd|git|pytest|unittest|cmake|npm|cargo|python3?|bash|printf|echo|cat|sed|head|tail|node|make|nvidia-smi)\b', dispatch)
                label = match[1] if match else helper[1] if helper else "Command output"
            if action == "Files" and re.search(r"\b(rg|grep|find|ls|git)\s", dispatch) and not re.search(r"\b(cat|sed|head|tail)\s", dispatch):
                paths = ()
            detail = Detail(cid, label, status="Reading" if action=="Files" else "Running",
                            paths=paths, focus=line_range(dispatch) if action=="Files" else (),
                            edit_output=action=="Code",
                            image_paths=filenames(dispatch,image=True,root=self.root))
        self.calls[cid] = (action, detail)
        while len(self.calls) > 40:
            self.calls.popitem(last=False)
        # Keep the existing saved-edit watcher and pair the terminal output separately.
        return detail if action!="Code" else None

    def result(self, cid, output, delta=False, code=None):
        if not isinstance(cid, str) or cid not in self.calls:
            return None
        action, item = self.calls[cid] if delta else self.calls.pop(cid)
        header = output[0].get("text") if isinstance(output,list) and output and isinstance(output[0],dict) else output
        cell = re.match(r"Script running with cell ID[ :]+(\d+)",header) if isinstance(header,str) else None
        if cell:
            self.cells[cell[1]] = (action,item)
            if len(self.cells)>32:
                self.cells.popitem(last=False)
        if isinstance(output,list):
            item.images = tuple(c["image_url"] for c in output if isinstance(c, dict)
                                and c.get("type") in ("image","input_image") and isinstance(c.get("image_url"),str)
                                and c["image_url"].startswith("data:image/"))[:6]
        if action == "Review":
            item.status = "Reviewed" if item.images else "Unavailable"
        else:
            text, exit_code, session = result_text(output)
            if delta:
                self.streaming.add(cid)
            if not delta and cid in self.streaming:
                self.streaming.discard(cid)
                if text and text.endswith(item.text):
                    item.text = ""
                elif text and item.text.endswith(text):
                    text = ""
            item.text = (item.text + text)[-32000:]
            if isinstance(session, (int,str)):
                self.sessions[str(session)] = (action, item)
                if len(self.sessions)>32:
                    self.sessions.popitem(last=False)
            elif not delta:
                for sid, (_, previous) in list(self.sessions.items()):
                    if previous is item:
                        del self.sessions[sid]
            status = code if isinstance(code, int) else exit_code
            if isinstance(status,int):
                item.status = f"Exit {status}"
            elif not delta and session is None and not cell:
                item.status = "Returned"
        if action=="Code":
            if not (item.text or item.images or item.status.startswith("Exit ")):
                return None
            action = "Run"
        return "Detail", (action, item)
