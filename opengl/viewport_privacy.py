"""Presentation-only substitutes for untrusted companion content in the viewport."""
from dataclasses import replace
import keyword
import re

from activity_details import Detail
from preview_data import Change


# Only language syntax may be copied into an anonymized line. Names and literals
# have no safe spelling rule: a perfectly ordinary identifier can be a username.
WORDS = frozenset(keyword.kwlist) | {"const", "let", "var", "function", "void", "struct"}
TOKEN = re.compile(r"""(?P<space>\s+)|(?P<comment>\#.*|//.*)|(?P<string>"(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?)|(?P<number>\d[\w.]*)|(?P<name>[^\W\d]\w*)|(?P<op>==|!=|>=|<=|=>|->|\*\*|[()\[\]{}:.,=+*%/<>!&|-])|.""")
PRIVATE_LINE = re.compile(r"(?i)password|passwd|secret|credential|bearer|(?:access|auth|api|gh)[_-]?(?:key|token)|private[_ -]?key|gh\s+auth|://|(?:gh[pousr]_|github_pat_)")
LABELS = {"Code":"File","Files":"File","Web":"Website","Review":"Image","Run":"Command",
          "Tests":"Test run","Task":"Task","Moment":"Activity"}
MESSAGES = {"You":"User request", "Update":"Progress update", "Reply":"Assistant reply"}


def code_structure(body):
    names = {}
    output = []
    for line in body.split("\n"):
        prefix = line[:1] if line.startswith(("+","-")) else ""
        code = line[len(prefix):]
        indent = " " * min(24,len(code.expandtabs(4))-len(code.expandtabs(4).lstrip()))
        code = code.strip()
        if not code:
            text = ""
        elif line.startswith(("@@","+++","---")):
            text = "Change region"
        elif PRIVATE_LINE.search(code):
            text = "[private line]"
        elif code.startswith(("#","//")):
            text = "# …"
        elif not re.search(r"[()=:{;}]|^(?:return|raise|import|from|pass|continue|break)\b",code):
            text = "…"
        else:
            parts = []
            for token in TOKEN.finditer(code):
                value,kind = token.group(),token.lastgroup
                if kind == "name":
                    if value not in WORDS:
                        value = names.setdefault(value,f"v{len(names)+1}")
                elif kind == "space":
                    value = " "
                elif kind == "number":
                    value = "number"
                elif kind == "string":
                    value = '"…"'
                elif kind == "comment":
                    value = "# …"
                elif kind != "op":
                    value = "…"
                parts.append(value)
            text = "".join(parts)
        output.append(prefix+indent+text)
    return "\n".join(output)


class ViewportPrivacy:
    def __init__(self):
        self.enabled = False
        self.names = {}

    def alias(self, kind, key):
        group = LABELS.get(kind,"Activity")
        names = self.names.setdefault(group,{})
        return names.setdefault(key,f"{group} {len(names)+1}")

    def present(self, obj, outcome=None):
        """Return display data only. The original memory entry still drives gaze."""
        name = self.alias(obj.kind,obj.name)
        if isinstance(obj.data,Change) and obj.kind in ("Code","Files"):
            data = Change(name,code_structure(obj.data.body), "Anonymized code",obj.data.focus)
        elif isinstance(obj.data,Detail) and obj.kind in ("Run","Tests"):
            state = {"success":"Passed" if obj.kind=="Tests" else "Succeeded",
                     "failure":"Failed","timeout":"Timed out","stopped":"Stopped",
                     "crash":"Crashed","empty":"No tests"}.get(outcome)
            state = state or ("Running" if obj.data.status=="Running" else "Activity")
            data = Detail(name,name,"Output hidden in Privacy mode",state)
        elif obj.kind == "Web":
            data = ("","Website preview hidden in Privacy mode",None)
        elif obj.kind == "Review":
            data = "Image preview hidden in Privacy mode"
        else:
            data = "Activity details hidden in Privacy mode"
        return replace(obj,name=name,data=data)

    def turn(self, turn):
        if not self.enabled:
            return turn
        return [(role,MESSAGES[role],"") for role,_,_ in turn]
