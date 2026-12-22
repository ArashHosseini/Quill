"""Per-chat working memory and binocular targets, in metres relative to the resting eyes."""
from collections import OrderedDict
from dataclasses import dataclass
import math
import re

import numpy as np


def terms(text):
    return frozenset(re.findall(r"[\w]+", text.casefold().replace("_", " "))) - {
        "of", "a", "an", "the", "and", "to", "my", "our", "please", "in", "we", "you",
        "can", "show", "this", "that", "me", "on", "it", "with", "for", "from",
        "py", "png", "jpg", "md", "html", "com", "https", "www", "opengl", "gnm"}


def topics(text):
    """Use a few descriptive words from a public update to link related work."""
    skip = {"checking","check","tests","testing","test","again","previous","earlier",
            "compare","back","look","into","that","will","then","when","what","with",
            "file","files","this","next","have","just","using","work","from","show",
            "first","same","only","last","them","viewer","before","after","other"}
    return frozenset(w for w in terms(text[:500]) if len(w)>=4 and w not in skip)


@dataclass
class Entry:
    key: str
    kind: str
    name: str
    local: np.ndarray
    changed: float
    version: int = 0
    data: object = None
    touched: float = -10000.
    release: float = -10000.
    span: float = 0.
    pinned: bool = False
    visits: int = 0
    resolved: bool = False
    context: frozenset = frozenset()

    monitor_point: object = None

    def strength(self, now):
        if self.pinned:
            return 1.
        t = (self.release-now) / max(self.span, .01)
        return min(1., max(0., t * 1.36))

    def point(self, performance, strength):
        if self.monitor_point is not None:
            return self.monitor_point
        # Recede from the default camera along the same sightline on fade.
        offset = self.local * (1.-.085*(1.-strength))
        return performance.eye_center + performance.frame @ offset


class Attention:
    capacity = 48

    def __init__(self):
        self.items = OrderedDict()
        self.primary = self.secondary = None
        self.since = 0.
        self.revision = 0
        self.serial = 0
        self.seconds = 22.
        self.aspect = 1.35
        self.comparing = False
        self.recalled = False
        self.badge = None
        self.context = frozenset()
        self.reading = None
        self.contact = False

    def _anchor(self, now, name):
        # Sample a curved volume in front of the head. Prefer open sightlines
        # and place related objects near each other when space permits.
        self.serial += 1
        tags = terms(name)
        occupied = [(obj.local, max(.035, obj.strength(now)), bool(tags & terms(obj.name)))
                    for obj in self.items.values()]
        best = -math.inf
        for i in range(53):
            k = i+53*self.serial
            side = (-1 if k%2 else 1)
            y = .126+.748*((k*.61803398875)%1)
            x = side*(.312+.064*((k*.41421356)%1))
            z = .218+.062*((k*.75487766)%1)
            # Fit the home volume to the portrait at creation, then leave it fixed.
            depth = .476-z
            v = np.array([x*2*.296*depth*self.aspect, (.5-y)*2*.296*depth-.028, z])
            score = -.7*abs(y-.40)-.25*abs(x-side*.34)
            for other, strength, related in occupied:
                dy = (other[1]+.028)/(.476-other[2]) - (v[1]+.028)/depth
                if other[0]*side > 0:
                    score -= strength*3.8*math.exp(-((dy/.13)**2))
                    if related:
                        score += .32*strength
            if score > best:
                best, point = score, v
        return point

    def store(self, key, kind, name, data, now, *, historic=False, resolved=False):
        obj = self.items.get(key)
        if obj is None:
            obj = Entry(key,kind,name,self._anchor(now,name),now)
            self.items[key] = obj
        obj.kind, obj.name, obj.data = kind, name, data
        obj.version += 1
        obj.changed = now
        obj.resolved = resolved
        if not historic and self.context:
            obj.context = self.context
        self.revision += 1
        if not historic:
            self.attend(key, now)
        self._trim(now)
        return obj

    def _trim(self, now):
        # Bound images separately to keep the decoded working set small.
        for key, obj in list(self.items.items()):
            if not obj.pinned and now-max(obj.changed,obj.touched) > 1800:
                del self.items[key]
                self.revision += 1
        for images, limit in ((True,12),(False,self.capacity)):
            candidates = [o for o in self.items.values() if not images or o.kind in ("Web","Review")]
            for obj in sorted(candidates,key=lambda o:(o.pinned, o.key==self.primary, max(o.changed,o.touched)))[:max(0,len(candidates)-limit)]:
                self.items.pop(obj.key,None)
                self.revision += 1

    def attend(self, key, now, companion=None, *, recall=False, compare=False):
        obj = self.items.get(key)
        if obj is None:
            return
        old = self.items.get(self.primary)
        resuming = not obj.strength(now) and bool(obj.visits)
        if old is not obj or resuming or recall:
            self.badge = None
            related = old and (terms(old.name) & terms(obj.name))
            self.secondary = companion if companion != key else None
            previous_activity = (old and old is not obj and old.kind != "Moment" and obj.kind != "Moment"
                                 and not recall and now-old.touched < 6.)
            if self.secondary is None and old is not obj and (related or previous_activity) and old.strength(now) > .2:
                self.secondary = old.key
            self.primary = key
            self.since = now
            self.comparing = bool(compare and self.secondary)
            self.recalled = recall or resuming
            self.revision += 1
            obj.visits += 1
        self.items.move_to_end(key)
        obj.touched = now
        obj.span = self.seconds*(.48 if obj.resolved else 1.)
        if obj.kind == "Moment":
            obj.span = min(7., self.seconds)
        obj.release = now+obj.span
        if companion in self.items:
            other = self.items[companion]
            other.touched, other.span, other.release = now, self.seconds, now+self.seconds

    def release(self, now, complete=False):
        self.reading = None
        self.primary = self.secondary = self.badge = None
        self.comparing = self.recalled = False
        for item in self.items.values():
            if item.release > now:
                remaining = min(item.release-now, (6 if complete else 3.5))
                item.span = remaining/max(item.strength(now), .01)*1.36
                item.release = now+remaining
        self.revision += 1

    def visible(self, now, limit):
        looking = self.fixation(now)
        def rank(obj):
            return (obj is looking, obj.key==self.primary, obj.key==self.secondary, obj.pinned,
                    obj.strength(now), obj.touched, obj.changed)
        return sorted((o for o in self.items.values() if o.strength(now)>.005),
                      key=rank, reverse=True)[:limit]

    def fixation(self, now):
        if self.contact:
            return None
        elapsed = now-self.since
        badge = self.items.get(self.badge)
        if badge and 1.52 < now-badge.touched < 3.18 and badge.touched >= self.since:
            return badge
        first = self.items.get(self.primary)
        if not first or first.strength(now)<.16:
            return None
        second = self.items.get(self.secondary)
        if second and second.strength(now)>.2:
            if (self.comparing and elapsed < 9 and int(elapsed/1.36)%2) or 2.25 < elapsed < 3.18:
                return second
        if first.kind == "Moment" and elapsed>2.65:
            return None
        # Break eye contact with unchanged objects even while their cards fade.
        if now-first.touched>(9 if self.comparing else 8):
            return None
        return first

    def match(self, words, now):
        """Resolve explicit object references and requests like 'that earlier image'."""
        if not words:
            return []
        compare = bool(words & {"compare","both","versus","vs","difference","between"})
        back = bool(words & {"back","earlier","previous","last","before","recall","revisit","original","old","compare","both","same","again"})
        groups = {"Review":{"image","images","picture","screenshot","portrait","render","photo"},
                  "Web":{"page","website","site","web","link"},
                  "Tests":{"test","tests","check","failure"},
                  "Run":{"command","terminal","run","log"},
                  "Code":{"diff","patch","edit","code","changes","file"},
                  "Files":{"file","files","source","script"}}
        matches = []
        for n, obj in enumerate(self.items.values()):
            if obj.kind=="Moment":
                continue
            tags = terms(obj.name)
            overlap = words & tags
            specific = overlap - {"image","test","tests","check","file","files","script","code","source","review","output","portrait"}
            group = bool(words & groups.get(obj.kind,set()))
            context = len(words & obj.context)
            topical = context>=2 or (back and context and group)
            if not specific and not (group and back) and not topical:
                continue
            if not back and len(specific)<2 and not topical and not (tags and tags.issubset(words)):
                continue
            score = len(specific)*3 + (tags<=words and bool(tags))*4 + int(group)*2 + .01*n
            score += min(3,context)*.75
            matches.append((score,obj.key))
        matches.sort(reverse=True)
        if not matches:
            return []
        keys = [k for _,k in matches[:2 if compare else 1]]
        self.attend(keys[0],now,keys[1] if len(keys)>1 else None,recall=True,compare=compare)
        return keys
