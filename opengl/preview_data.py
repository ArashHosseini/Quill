"""Project-scoped saved diffs and separately labeled submitted edits."""
from collections import deque
from dataclasses import dataclass
from difflib import unified_diff
import json
from pathlib import Path, PureWindowsPath
import os
import re
from threading import Event, Thread

from page_snapshot import public_url


ROOT = Path(__file__).resolve().parents[1]
SUFFIXES = frozenset(".py .pyi .glsl .vert .frag .slang .cpp .h .hpp .cu .c .sh .js .ts .tsx .jsx .css .html .md .toml .rs .wgsl .cmake .ps1 .psm1 .bat .cmd .cs .csproj .sln".split())
SKIP = {"node_modules", "__pycache__", "build", "dist", "venv", "third_party", "vendor",
        "target", "site-packages", "CMakeFiles"}
SENSITIVE = re.compile(r"(?:secret|credential|password|private[_-]?key|token[s]?\.|\.env\b)", re.I)
MAX_BYTES = 256*1024


def page_hint(payload, args):
    """Recognize literal opens only. A link mentioned in text is not a visit."""
    action = payload.get("action")
    if isinstance(action, dict):
        if action.get("type") == "search":
            return "search"
        url = action.get("url")
        if public_url(url):
            return url
    if payload.get("name") in ("exec", "functions.exec"):
        call = re.search(r"tools\.web__run\s*\(", args[:1200])
        if not call:
            return ""
        args = args[call.end():].split(");", 1)[0]
    elif args.lstrip().startswith("{"):
        import json
        try:
            data = json.loads(args)
            if isinstance(data, dict) and isinstance(data.get("code"), str):
                args = data["code"]
        except (ValueError, RecursionError):
            pass
    code = args[:8192].replace(r"\/", "/")
    field = re.search(r"""["']?(?:open|find|screenshot)["']?\s*:\s*\[""", code)
    if field:
        opening = code[field.end():].split("]", 1)[0]
        for url in re.findall(r"""["']?ref_id["']?\s*:\s*["'`](https://[^"'`\s]+)["'`]""", opening):
            if public_url(url):
                return url
    if re.search(r"""["']?(?:search_query|image_query|literature_search_query)["']?\s*:""", code):
        return "search"
    if "cua_repl" in str(payload.get("name")) or payload.get("name") in ("browser", "js"):
        match = re.search(r"""(?:\.goto|\.navigate|\.createBrowserTab)\(\s*(?:["']\w+["'],\s*)?["'](https://[^"']+)["']""", code)
        if match and public_url(match[1]):
            return match[1]
    return ""


def opened_page(output):
    """Resolve an opaque open/click from its public web result heading only."""
    if not isinstance(output, str):
        return ""
    heading = re.search(
        r"\((https://[^\s]+)\)\r?\n[^\n]{0,80}turn\d+view\d+[^\n]{0,80}\[wordlim:",
        output[:1800])
    return heading[1] if heading and public_url(heading[1]) else ""


def portable_path(value):
    # Codex on Windows may supply Win32 extended length drive paths.
    value = str(value).replace(chr(92),"/")
    return value[4:] if re.match(r"^//[?]/[a-zA-Z]:/",value) else value


def allowed(name):
    path = Path(name)
    return (not path.anchor and ":" not in name and chr(92) not in name and "\0" not in name and path.suffix.lower() in SUFFIXES
            and not SENSITIVE.search(name) and len(name) < 280
            and all(not p.startswith(".") and p not in SKIP for p in path.parts))


def project_root(value):
    """Only a concrete project directory from the active chat's metadata."""
    if not value:
        return None
    try:
        path = Path(portable_path(value))
        if (path.drive.startswith(chr(92)) or not path.is_absolute()
                or ".." in path.parts or len(path.parts)<3):
            return None
        resolved = path.resolve(strict=True)
        if (resolved in (Path.home().resolve(),Path("/tmp")) or not resolved.is_dir()
                or len(resolved.parts)<3):
            return None
        if resolved!=path:
            # Windows expands 8.3 names (e.g. RUNNER~1) during resolve().
            # Keep the spelling used by the chat, but never follow a link
            # or junction to accept an otherwise out-of-scope project.
            if os.name!="nt" or "~" not in str(path):
                return None
            if any(p.is_symlink() or p.is_junction() for p in (path,*path.parents)):
                return None
        return path
    except (ValueError,OSError,RuntimeError):
        return None


def relative_name(raw, root):
    raw = portable_path(raw.strip())
    # Do lexical drive checks before any filesystem access. Never resolve a
    # foreign drive, UNC path, rooted-relative path or alternate data stream.
    if raw.startswith("//"):
        return None
    windows = isinstance(root,PureWindowsPath)
    path = PureWindowsPath(raw) if windows else Path(raw)
    if path.is_absolute():
        if root is None or not path.is_relative_to(root):
            return None
        path = path.relative_to(root)
    name = path.as_posix()
    return name if allowed(name) else None


def edit_hints(args, root=ROOT):
    """Patch headers take precedence over strings inside a patch or heredoc."""
    paths = re.findall(r"^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$", args, re.M)
    if not paths:
        paths = re.findall(r'''(?i)\b(?:Set-Content|Add-Content|Out-File|New-Item|Remove-Item)\s+(?:-(?:LiteralPath|Path|FilePath)\s+)?['"]([^'"]+)['"]''',args)
    if not paths:
        paths = re.findall(r"""(?i)(?<![\w./-])((?:[a-z]:)?(?:/|\./)?[\w./-]+\.\w{1,8})(?![\w./-])""", portable_path(args[:1800].split("<<",1)[0]))
    if not paths:
        paths = re.findall(r"""['"]([\w./-]+\.\w{1,8})['"]""", args[:900])
    result = []
    for path in paths:
        path = relative_name(path,root)
        if path and path not in result:
            result.append(path)
    return tuple(result[:12])


@dataclass
class Change:
    name: str
    body: str
    summary: str
    focus: int


@dataclass(frozen=True)
class Edits:
    paths: tuple
    excerpts: tuple


def completed_changes(payload):
    """Confirmed file-change records from the current and legacy feed formats."""
    if payload.get("type") == "patch_apply_end" and payload.get("success") is True:
        changes = payload.get("changes")
    else:
        item = payload.get("item")
        if (payload.get("type")!="item_completed" or not isinstance(item,dict)
                or item.get("type")!="FileChange" or item.get("status")!="completed"):
            return {}
        changes = item.get("changes")
    return changes if isinstance(changes,dict) else {}


def saved_edits(changes, root):
    excerpts = []
    for path, data in changes.items():
        if not isinstance(data,dict) or not isinstance(path,str):
            continue
        target = data.get("move_path") or path
        name = relative_name(target,root) if isinstance(target,str) else None
        if not name or not relative_name(path,root):
            continue
        body = data.get("unified_diff")
        if not isinstance(body,str):
            content = data.get("content")
            marker = {"add":"+","delete":"-"}.get(data.get("type"))
            if not marker or not isinstance(content,str):
                continue
            body = "\n".join(marker+line for line in content[:32000].splitlines())
        if body:
            excerpts.append((name,"Saved diff",body[:32000]))
    return Edits(tuple(e[0] for e in excerpts),tuple(excerpts)) if excerpts else None


def edit_event(args, root=ROOT):
    """Read literal edit payloads without running the surrounding command."""
    base = None
    try:
        payload = json.loads(args) if args.lstrip().startswith("{") else None
    except (ValueError,RecursionError):
        payload = None
    if isinstance(payload,dict) and isinstance(payload.get("cmd",payload.get("command")),str):
        args = payload.get("cmd",payload.get("command"))
        base = payload.get("workdir")
    elif "tools.exec_command" in args:
        literal = re.search(r'''["']?cmd["']?\s*:\s*(?=")''',args)
        if literal:
            try:
                args = json.JSONDecoder().raw_decode(args,literal.end())[0]
            except ValueError:
                pass
    args = args.replace("\r\n","\n")
    cd = re.search(r"""\bcd\s+['"]?([\w./-]+)['"]?\s*(?:&&|;|\n)""",args[:500].split("<<",1)[0].split("*** Begin Patch",1)[0])
    if cd:
        base = Path(base or "")/cd[1] if isinstance(base,(str,type(None))) else cd[1]
    if base and isinstance(base,(str,Path)) and root:
        candidate = root/portable_path(base)
        if not candidate.is_relative_to(root) or ".." in candidate.parts:
            return ()
        root_for_event = candidate
    else:
        root_for_event = root
    paths = edit_hints(args,root_for_event)
    excerpts = []
    chunks = re.split(r"^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$",args,flags=re.M)
    for raw,body in zip(chunks[1::2],chunks[2::2]):
        name = relative_name(raw,root_for_event)
        if name and name in paths:
            lines = [s for s in body.split("*** End Patch",1)[0].splitlines() if s.startswith(("+","-"," ","@@"))]
            if any(s.startswith(("+","-")) for s in lines):
                excerpts.append((name,"Patch","\n".join(lines)))
    if len(chunks)==1:
        # A quoted here-document carries the source, including for commands
        # that run in another directory or on an unavailable filesystem.
        for m in re.finditer(r"""\bcat\s*(>>?)\s*["']?(\$?[\w./-]+)["']?\s*<<-?\s*["']?(\w+)["']?[ \t]*\r?\n""",args):
            raw = m[2]
            if raw.startswith("$"):
                assignment = re.search(r"""\b"""+re.escape(raw[1:])+r"""=['"]?([\w./-]+)['"]?(?:\s|;|$)""",args[:m.start()])
                if not assignment:
                    continue
                raw = assignment[1]
            name = relative_name(raw,root_for_event)
            end = re.search(r"^"+re.escape(m[3])+r"(?=\s|$|[`'\"])",
                            args[m.end():],re.M)
            if name and end:
                body = args[m.end():m.end()+end.start()]
                excerpts.append((name,"Append" if m[1]==">>" else "Write",body))
        if not excerpts and paths:
            for m in re.finditer(r"""\bsed\s+-i\s+(['"])([^\n]+?)\1\s+['"]?([\w./-]+)""",args):
                name = relative_name(m[3],root_for_event)
                if name and name in paths:
                    excerpts.append((name,"sed",m[2]))
        if not excerpts and paths and (".write_text(" in args or ".write(" in args):
            script = re.search(r"""\bpython3?\s*(?:-\s*)?<<\s*['"]?(\w+)['"]?\s*\n(.*?)\n\1\b""",args,re.S)
            if script:
                target = next((name for name in paths if name in script[2]),None)
                if target:
                    excerpts.append((target,"Edit script",script[2]))
    if root_for_event != root:
        directory = root_for_event.relative_to(root)
        paths = tuple((directory/name).as_posix() for name in paths if allowed((directory/name).as_posix()))
        excerpts = [((directory/name).as_posix(),kind,body) for name,kind,body in excerpts if allowed((directory/name).as_posix())]
    if not excerpts:
        return paths
    names = tuple(dict.fromkeys([n for n,_,_ in excerpts]+list(paths)))[:12]
    return Edits(names,tuple(e for e in excerpts[:12] if e[0] in names))


def change(name, old, new):
    before, after = (old or "").splitlines(), (new or "").splitlines()
    lines = list(unified_diff(before, after, n=2, lineterm=""))[2:]
    plus = sum(s.startswith("+") for s in lines)
    minus = sum(s.startswith("-") for s in lines)
    kind = "New" if old is None else "Deleted" if new is None else "Saved"
    summary = f"{kind}   +{plus}  −{minus}"
    if not lines:
        summary = kind + "   ·   Whitespace or empty file"
    focus = next((i for i, s in enumerate(lines) if s.startswith(("+","-"))), 0)
    return Change(name, "\n".join(lines), summary, focus)


class SavedFiles:
    """Bounded in-memory baseline. Diff only files named in a paired edit event."""
    def __init__(self, root=ROOT, *, background=False):
        self.root = root.resolve()
        self.before = {}
        self.watching = {}
        self.stats = {}
        self.stop = Event()
        self.scanned = set()
        self.worker = None
        if background:
            self.worker = Thread(target=self.scan,daemon=True,name="Companion source index")
            self.worker.start()
        else:
            self.scan()

    def close(self):
        self.stop.set()

    def read(self, name):
        path = self.root/name
        try:
            if not allowed(name) or path.resolve() != path or not path.is_file():
                return None
            if path.stat().st_size > MAX_BYTES:
                return None
            with path.open("rb") as stream:
                data = stream.read(MAX_BYTES+1)
            if len(data) <= MAX_BYTES:
                # Windows PowerShell may write UTF-16LE with a BOM.
                if data.startswith((b"\xff\xfe", b"\xfe\xff")):
                    text = data.decode("utf-16")
                else:
                    text = data.decode("utf-8-sig")
                if "\0" not in text:
                    return text.replace("\r\n","\n")
        except (OSError, UnicodeError, RuntimeError, ValueError):
            return None

    def scan(self):
        # Breadth-first so one deep asset tree cannot delay every source folder.
        pending = deque([self.root])
        size = 0
        while pending and not self.stop.is_set():
            base = pending.popleft()
            try:
                if base.resolve()!=base:
                    continue
                with os.scandir(base) as entries:
                    for entry in entries:
                        if self.stop.is_set() or size>16*1024*1024 or len(self.before)>8192:
                            return
                        if entry.name.startswith(".") or entry.name in SKIP or entry.is_junction():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if len(pending)+len(self.scanned)<24000:
                                pending.append(Path(entry.path))
                            continue
                        if os.path.splitext(entry.name)[1].lower() not in SUFFIXES:
                            continue
                        name = Path(entry.path).relative_to(self.root).as_posix()
                        text = self.read(name)
                        if text is not None:
                            self.before.setdefault(name,text)
                            size += len(text)
                self.scanned.add(base)
            except (OSError,RuntimeError):
                continue

    def watch(self, names):
        for name in names:
            if allowed(name):
                if name not in self.before and (self.root/name).parent not in self.scanned:
                    self.before[name] = self.read(name)
                self.watching.pop(name, None)
                self.watching[name] = self.before.get(name)
                self.stats.pop(name, None)
        while len(self.watching) > 24:
            del self.watching[next(iter(self.watching))]

    def poll(self):
        result = []
        for name, previous in self.watching.items():
            try:
                if (self.root/name).resolve()!=self.root/name:
                    continue
                info = (self.root/name).lstat()
                stamp = (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
            except FileNotFoundError:
                stamp = None
            except (OSError,RuntimeError):
                continue
            if name in self.stats and self.stats[name] == stamp:
                continue
            self.stats[name] = stamp
            current = self.read(name)
            if current is None and (self.root/name).exists():
                continue
            if current == previous:
                continue
            self.watching[name] = current
            result.append(change(name, previous, current))
            self.before[name] = current
        return result
