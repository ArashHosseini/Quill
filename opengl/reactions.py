"""Small, deterministic event rules for the companion's authored expressions."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Cue:
    title: str
    emotions: tuple
    # A transient target exists only when there is a specific event to look at.
    target: str = ""
    tone: str = "chat"


BASE = {
    "Thinking": Cue("Quiet pause", ("Thinking","Reflection")),
    "Input": Cue("Waiting for you", ("Listening","Curiosity","Listening")),
    "Ready": Cue("Ready", ("Serenity",)),
    "Task": Cue("Working", ("Curiosity","Reflection")),
    "Listening": Cue("Reading your request", ("Listening","Curiosity"), "New request"),
    "Web": Cue("Browsing", ("Intrigue","Curiosity","Reflection")),
    "Files": Cue("Inspecting files", ("Recognition","Reflection")),
    "Review": Cue("Reviewing visuals", ("Intrigue","Recognition")),
    "Code": Cue("Editing code", ("Reflection","Composure")),
    "Run": Cue("Running a command", ("Anticipation","Listening")),
    "Tests": Cue("Running checks", ("Anticipation","Reflection")),
    "Update": Cue("Progress update", ("Recognition","Composure"), "Update", "note"),
    "Reply": Cue("Responding", ("Acceptance","Composure"), "Reply", "note"),
    "Done": Cue("Request complete", ("Composure","Serenity"), "Reply sent", "note"),
    "Stopped": Cue("Request stopped", ("Restraint","Acceptance"), "Stopped", "caution"),
}


class QuietPause:
    """Infer a single reflective gesture from a pause in visible work."""
    def __init__(self):
        self.last = None
        self.since = 0.
        self.recent = False

    def active(self, activity, now, available, focused):
        key = (activity, activity.revision)
        if key!=self.last:
            # Do not animate historical work when opening or switching chats.
            self.recent = self.last is not None and self.last[0] is activity
            self.last = key
            self.since = now
        if not available or focused:
            self.since = now
            return False
        if not self.recent or activity.state in ("Ready","Stopped","Done","Reply"):
            return False
        if activity.status.request or (activity.state in ("Tests","Run") and activity.status.level=="pending"):
            return False
        explicit = activity.state=="Update" and re.search(
            r"\bI(?:'m|’m| am|’ll|'ll| will) (?:think(?:ing)? (?:through|about)|"
            r"weigh(?:ing)? |consider(?:ing)? |reason(?:ing)? through)", activity.progress, re.I)
        wait = .5 if explicit else 4.5 if activity.state in ("Listening","Update") else 6.
        return now-self.since >= wait


def chat_cue(text):
    """Classify a user message locally. Never keep its text in a cue."""
    s = " ".join(text.lower().replace("’","'").split())[:1200]
    if re.search(r"\b(i'm sad|i am sad|i lost|my condolences|heartbroken|grieving)\b", s):
        return Cue("Listening", ("Sadness","Vulnerability","Listening"), "Listening")
    if re.search(r"\b(still broken|doesn't work|didn't work|wrong|not working|still fails|that's incorrect)\b", s):
        return Cue("Reading feedback", ("Concern","Acceptance","Reflection"), "Correction", "caution")
    if re.search(r"\b(haha+|lol|hilarious|that's funny)\b|😂|🤣", s):
        return Cue("Sharing a laugh", ("Amusement","Laughter","Delight"), "Laughter", "warm")
    if re.search(r"\b(joke|playful|kidding|teasing)\b|😉", s):
        return Cue("Playful exchange", ("Playfulness","Amusement"), "Playful chat", "warm")
    if re.search(r"\b(i love (it|this)|you're amazing|you are amazing|beautiful work)\b|❤️|🥰", s):
        return Cue("Appreciation", ("Shyness","Affection","Gratitude"), "Appreciation", "warm")
    if re.search(r"\b(thanks|thank you|thx|great work|well done)\b", s):
        return Cue("Acknowledging thanks", ("Gratitude","Shyness"), "Thanks", "warm")
    if re.search(r"\b(it works|that worked|fixed it|looks perfect)\b", s):
        return Cue("Positive feedback", ("Relief","Delight"), "Confirmed", "good")
    if re.search(r"\b(are you sure|double.check|does that make sense)\b", s):
        return Cue("Reconsidering", ("Skepticism","Doubt","Reflection"), "Double check")
    if "?" in s or re.match(r"(how|why|what|when|where|can we|could we)\b", s):
        return Cue("Reading your question", ("Curiosity","Listening","Reflection"), "Question")
    return BASE["Listening"]


def progress_cue(text):
    """Recognize reported developments, not plans, examples or inferred reasoning."""
    for phrase in re.split(r"[.!?\n]+\s*", text.lower().replace("’","'")[:2000]):
        if re.search(r"\b(if|might|could|haven't|hasn't|didn't|not|never|would|example)\b", phrase):
            continue
        if re.search(r"\b(i was wrong|my mistake|i missed|i overlooked|i made a mistake)\b", phrase):
            return Cue("Correcting a mistake", ("Embarrassment","Acceptance"), "Correction", "caution")
        if re.search(r"\b(i found|i've found|i identified|i isolated|i located) (?:the |a |an )?(cause|root cause|issue|bug|solution|fix|problem|workaround)\b", phrase):
            return Cue("Finding reported", ("Realization","Hope","Reflection"), "Finding", "idea")
        if re.search(r"\b(i fixed|i've fixed|i resolved|i solved|the fix worked|the solution works)\b", phrase):
            return Cue("Fix reported", ("Realization","Relief","Hope"), "Fix found", "idea")
        if re.search(r"\b(i'm blocked|i hit a blocker|i can't proceed|i couldn't resolve)\b", phrase):
            return Cue("Blocked", ("Disappointment","Concern","Reflection"), "Blocked", "caution")
        if re.search(r"\b(unexpected|contradiction|inconsistent results)\b", phrase):
            return Cue("Unexpected result", ("Confusion","Skepticism"), "Unexpected", "caution")
    return None


# A pytest summary can put errors after passes, skips or warnings. Match the
# count list as a unit so arbitrary text containing "passed" is not a verdict.
PYTEST_COUNT = r"\d+ (?:passed|failed|errors?|skipped|xfailed|xpassed|deselected|warnings?|reruns?)"
PYTEST_SUMMARY = re.compile(
    rf"^[= \t]*(?P<counts>{PYTEST_COUNT}(?:,\s*{PYTEST_COUNT})*)(?: in [^\n]*)?[= \t]*$",
    re.I | re.M,
)


def verdict(action, item):
    """Use a finished process or an anchored summary, never an isolated keyword."""
    if item.status in ("Hidden", "Running", "Reading"):
        return None
    tail = item.text[-3500:].strip()
    match = re.fullmatch(r"Exit (-?\d+)", item.status)
    code = int(match[1]) if match else None
    if code in (-11, -6, 134, 139) or re.search(r"(?im)^(segmentation fault|fatal python error:|core dumped)", tail):
        return "crash"
    if code in (124, 137, -9) or re.search(r"(?im)^command timed out\b", tail):
        return "timeout"
    if code in (-2, 130):
        return "stopped"
    if action == "Tests":
        if re.search(r"(?im)^=*\s*(no tests ran|ran 0 tests|no tests collected)\b", tail):
            return "empty"
        if re.search(r"(?im)^(?:FAILED(?: \(|$)|FAIL: |ERROR: )", tail):
            return "failure"
        summaries = [m["counts"] for m in PYTEST_SUMMARY.finditer(tail)]
        if any(re.search(r"\b[1-9]\d* (?:failed|errors?)\b", s, re.I) for s in summaries):
            return "failure"
        passed = any(re.search(r"\b[1-9]\d* passed\b", s, re.I) for s in summaries)
        if code is None and (passed or re.search(r"(?im)^OK(?: \(.*\))?\s*$", tail)):
            return "success"
    if code is not None:
        return "success" if code == 0 else "failure"
    return None


class Reactions:
    """Track failed jobs within one request, including retries and late results."""
    def __init__(self):
        self.current = BASE["Ready"]
        self.failed = {}
        self.jobs = {}
        self.finished = set()

    @staticmethod
    def job_key(data):
        names = tuple(p for p in data.paths if not p.endswith("companion_run.py"))
        return names or (data.label,)

    def begin(self, action, data):
        if action == "Listening":
            self.__init__()
        if action == "User":
            self.current = data
            return
        if action == "Reply" and data:
            self.current = data
            return
        if action in ("Done","Reply") and self.current.tone in ("idea","good","caution") and (
                not self.failed or self.current.tone == "caution"):
            return
        if action in ("Reply","Done") and self.failed:
            self.current = Cue("Unresolved check", ("Concern","Acceptance","Composure"), "Unresolved", "caution")
            return
        cue = BASE[action]
        if action == "Update":
            cue = progress_cue(data) or cue
        elif action in ("Run","Tests") and data:
            label = self.job_key(data)
            self.jobs[action] = (data.id, label)
            self.finished.discard(action)
            if (action, label) in self.failed:
                cue = Cue("Trying again", ("Hope","Anticipation"), "Retry", "idea")
        elif action == "Code" and self.failed:
            cue = Cue("Reworking the fix", ("Reflection","Hope"), "Revising", "idea")
        elif action == "Files" and self.failed:
            cue = Cue("Investigating", ("Skepticism","Reflection"))
        elif action == "Web" and self.failed:
            cue = Cue("Looking for alternatives", ("Doubt","Intrigue","Reflection"))
        elif action == "Review" and self.failed:
            cue = Cue("Checking the result", ("Unease","Recognition"))
        self.current = cue

    def result(self, action, item):
        if action not in ("Tests","Run") or action in self.finished:
            return False
        job, label = self.jobs.get(action, (item.id, self.job_key(item)))
        # A runner can mirror the same job under a different pipe ID.
        if job != item.id and not getattr(item, "mirrored", False):
            return False
        outcome = verdict(action, item)
        if not outcome:
            return False
        self.finished.add(action)
        key = action, label
        count = self.failed.get(key, 0)
        if outcome == "success":
            self.failed.pop(key, None)
            if count:
                self.current = Cue("Checks recovered" if action=="Tests" else "Command recovered",
                                   ("Relief","Delight","Composure"), "Recovered", "good")
            elif action == "Tests":
                self.current = Cue("Checks passed", ("Delight","Composure"), "Passed", "good")
            else:
                self.current = Cue("Command finished", ("Recognition","Composure"), "Exit 0", "good")
        elif outcome == "empty":
            self.current = Cue("No tests ran", ("Confusion","Doubt"), "No tests", "caution")
        elif outcome == "stopped":
            self.current = BASE["Stopped"]
        else:
            self.failed[key] = count+1
            if outcome == "crash":
                self.current = Cue("Process crashed", ("Alarm","Fear","Concern"), "Crash", "caution")
            elif outcome == "timeout":
                self.current = Cue("Timed out", ("Unease","Disappointment","Reflection"), "Timeout", "caution")
            elif count >= 3:
                self.current = Cue("Persistent failure", ("Anger","Restraint","Reflection"), "Still failing", "caution")
            elif count == 2:
                self.current = Cue("Retry failed", ("Irritation","Aversion","Restraint"), "Retry failed", "caution")
            elif count == 1:
                self.current = Cue("Retry failed", ("Disbelief","Disappointment","Reflection"), "Retry failed", "caution")
            elif action == "Tests":
                self.current = Cue("Checks failed", ("Surprise","Concern","Reflection"), "Failed", "caution")
            else:
                self.current = Cue("Nonzero exit", ("Confusion","Doubt","Reflection"), "Check exit", "caution")
        return True
