"""Fixations on displayed edit text. Only Qt knows where wrapped text landed."""
from dataclasses import dataclass
import re

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QTextCursor, QTextFormat
from PySide6.QtWidgets import QPushButton, QTextEdit

from edit_navigation import EditNavigation


@dataclass(frozen=True)
class Stop:
    block: int
    start: int
    end: int
    label: str


def sample(rows, count):
    if len(rows)<=count:
        return rows
    return [rows[round(i*(len(rows)-1)/(count-1))] for i in range(count)]


def replacements(lines):
    """Pair adjacent removed/added runs and locate the changed span on each side."""
    spans = {}
    removed = []
    for i,line in enumerate(lines):
        if line.startswith("-"):
            if i==0 or not lines[i-1].startswith("-"):
                removed = []
            removed.append(i)
            index = 0
        elif line.startswith("+") and removed:
            if index>=len(removed):
                continue
            j = removed[index]
            index += 1
            a,b = lines[j][1:],line[1:]
            left = right = 0
            while left<min(len(a),len(b)) and a[left]==b[left]:
                left += 1
            while right<min(len(a),len(b))-left and a[-1-right]==b[-1-right]:
                right += 1
            spans[j] = left,len(a)-right
            spans[i] = left,len(b)-right
        else:
            removed = []
    return spans


def changed_rows(change):
    """Keep the original file line numbers even when reviewing a single region."""
    lines = change.body.split("\n")
    rows = []
    old = new = None
    diff = change.summary not in ("Submitted write","Submitted edit script","Submitted sed")
    for n,line in enumerate(lines):
        match = re.match(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@",line)
        if diff and match:
            old,new = map(int,match.groups())
            continue
        if diff and line.startswith("@@"):
            old = new = None
            continue
        if diff and line.startswith(("+","-")):
            added = line[0]=="+"
            number = new if added else old
            label = ("+" if added else "−")+f"L{number}" if number is not None else f"Row {n+1}"
            rows.append((n,1,label))
            if old is not None:
                old += int(not added)
                new += int(added)
        elif diff and old is not None and line.startswith(" "):
            old += 1
            new += 1
    if not rows:
        rows = [(n,0,f"Row {n+1}") for n,s in enumerate(lines) if s.strip()]
    return rows


def reading_plan(change, region=None):
    """Choose neighboring fixations from the complete edit or a selected region."""
    lines = change.body.split("\n")
    rows = changed_rows(change)
    if region is not None:
        rows = [row for row in rows if region.contains(row[0])]
    spans = replacements(lines) if rows and rows[0][1] else {}
    # Keep both ends of a large edit in the active gaze interval.
    if len(rows)>18:
        # Scan neighboring lines before moving on, even in a very large paste.
        starts = sample(range(len(rows)-2),6)
        rows = [row for start in starts for row in rows[start:start+3]]
    stops = []
    for n,offset,label in rows:
        words = list(re.finditer(r"[\w.]+|[^\s\w.]+",lines[n][offset:]))
        if not words:
            stops.append(Stop(n,0,min(1,len(lines[n])),label))
            continue
        content = [word for word in words if re.search(r"\w",word[0])] or words
        if n in spans:
            start,end = spans[n]
            content = [w for w in words if w.start()<end and w.end()>start] or content
        count = min(18//len(rows),1+min(2,len(lines[n].strip())//15))
        chosen = sample(content,count) if count>1 else [content[len(content)//2]]
        if len(chosen)==1 and offset and len(content)>1 and "=" in lines[n] and n not in spans:
            chosen = [content[-1]]
        # QTextCursor offsets count UTF-16 code units, including surrogate pairs.
        units = lambda i: len(lines[n][:offset+i].encode("utf-16-le"))//2
        for word in chosen:
            stops.append(Stop(n,units(word.start()),units(word.end()),label))
    return stops


def unproject(mvp, anchor, pixel, width, height):
    """Put the on-screen word on a camera-facing plane through the card anchor."""
    clip = mvp @ np.r_[anchor,1.]
    if clip[3]<=.02 or width<1 or height<1:
        return None
    clip[:2] = clip[3]*np.array([2*pixel[0]/width-1,1-2*pixel[1]/height])
    # Keep the anchor's eye-space depth (clip w). Solving x, y and w
    # directly also avoids losing precision to the near/far depth mapping.
    rows = np.asarray(mvp,dtype=float)[[0,1,3]]
    try:
        p = np.linalg.solve(rows[:,:3],clip[[0,1,3]]-rows[:,3])
    except np.linalg.LinAlgError:
        return None
    return p if np.isfinite(p).all() else None


class LineReader(QObject):
    """Synchronize both text views and return a visible word in viewer pixels."""
    focus_requested = Signal()

    def __init__(self, card):
        super().__init__(card)
        self.card = card
        self.follow = QPushButton("Follow")
        self.follow.setAccessibleName("Follow code edits")
        self.follow.setToolTip("Follow changed lines. Scroll to pause, click to resume.")
        self.follow.setCheckable(True)
        self.follow.setChecked(True)
        self.follow.setFixedSize(63,22)
        self.follow.setStyleSheet("""
            QPushButton:checked { color:#b5f5e1; background:#20453e; }
            QPushButton:!checked { color:#ffd091; background:#483521; }
        """)
        self.follow.toggled.connect(self.toggle)
        self.resume = QPushButton("Follow edits")
        self.resume.clicked.connect(lambda: self.follow.setChecked(True))
        self.resume.hide()
        self.navigation = EditNavigation(card.dialog)
        self.navigation.selected.connect(self.review)
        self.navigation.replay.connect(self.replay)
        self.restart = QPushButton("↻")
        self.restart.setFixedSize(24,22)
        self.restart.setAccessibleName("Replay edit")
        self.restart.setToolTip("Read this edit again from the beginning")
        self.restart.clicked.connect(self.replay)
        self.change = None
        self.region = None
        self.plan = []
        self.index = 0
        self.last_time = None
        self.elapsed = 0.
        self.marked = {}
        self.pixel = None
        self.visits = None
        for area in (card.diff,card.full):
            area.installEventFilter(self)
            area.viewport().installEventFilter(self)
            for bar in (area.verticalScrollBar(),area.horizontalScrollBar()):
                bar.sliderPressed.connect(self.pause)
                bar.actionTriggered.connect(self.pause)

    def eventFilter(self, obj, event):
        if event.type()==QEvent.Wheel or (event.type()==QEvent.KeyPress and event.key() in (
                Qt.Key_Up,Qt.Key_Down,Qt.Key_PageUp,Qt.Key_PageDown,Qt.Key_Home,Qt.Key_End)):
            self.pause()
        if event.type()==QEvent.MouseMove and event.buttons() & Qt.LeftButton:
            self.pause()
        return False

    def pause(self):
        self.follow.setChecked(False)

    def toggle(self, enabled):
        self.follow.setText("Follow" if enabled else "Resume")
        self.resume.setVisible(not enabled)
        self.last_time = None
        self.clear_marks()

    def clear_marks(self):
        for area in self.marked:
            area.setExtraSelections([])
        self.marked.clear()
        self.pixel = None

    def load(self, obj):
        self.change = obj.data
        self.navigation.reset(changed_rows(self.change))
        self.reset_plan()
        self.restart.setEnabled(bool(self.plan))
        self.visits = obj.visits
        for area in (self.card.diff,self.card.full):
            pos = area.verticalScrollBar().value()
            horizontal = area.horizontalScrollBar().value()
            area.colors.enabled = obj.data.summary not in ("Submitted write","Submitted edit script","Submitted sed")
            area.setPlainText(obj.data.body)
            if not self.follow.isChecked():
                area.verticalScrollBar().setValue(pos)
                area.horizontalScrollBar().setValue(horizontal)
            elif self.plan:
                self.place(area,False)

    def reset_plan(self, region=None):
        self.clear_marks()
        self.region = region
        self.plan = reading_plan(self.change, region)
        self.index = 0
        self.elapsed = 0.
        self.last_time = None
        if self.plan:
            self.navigation.track(self.plan[0].block)

    def review(self, region):
        """Move the compact card, expanded view and gaze to the same change."""
        if self.change is None:
            return
        self.reset_plan(region)
        if not self.plan:
            return
        if self.follow.isChecked():
            self.focus_requested.emit()
        else:
            self.follow.setChecked(True)
        for area in (self.card.diff, self.card.full):
            if region is None:
                # Preserve the opening hunk header and context on replay.
                # place() will still scroll if the first edit is below the fold.
                area.verticalScrollBar().setValue(0)
                area.horizontalScrollBar().setValue(0)
            self.place(area,True)

    def replay(self):
        self.review(None)

    def place(self, area, active):
        stop = self.plan[self.index]
        block = area.document().findBlockByNumber(stop.block)
        if not block.isValid():
            return None
        cursor = QTextCursor(block)
        pos = block.position()
        cursor.setPosition(pos+min(block.length()-1,(stop.start+stop.end)//2))
        rect = area.cursorRect(cursor)
        viewport = area.viewport()
        tag = (self.index,active,viewport.width(),viewport.height())
        if self.marked.get(area)!=tag:
            pad = min(rect.height()//2,viewport.height()//6)
            if (rect.top()<pad or rect.bottom()>viewport.height()-pad
                    or rect.left()<0 or rect.right()>=viewport.width()):
                area.setTextCursor(cursor)
                area.centerCursor()
                rect = area.cursorRect(cursor)
                # Leave space for the next lines, staying inside the current
                # wrapped block even if it is taller than the viewport.
                if rect.top()>viewport.height()*.39 and rect.height()>0:
                    bar = area.verticalScrollBar()
                    before = bar.value()
                    bar.setValue(before+max(0,(rect.top()-viewport.height()//4)//rect.height()))
                    rect = area.cursorRect(cursor)
                    if rect.top()<0:
                        bar.setValue(before)
                        rect = area.cursorRect(cursor)
            selections = []
            if active:
                row = QTextEdit.ExtraSelection()
                row.cursor = cursor
                row.format.setBackground(QColor(160,145,255,42))
                row.format.setProperty(QTextFormat.FullWidthSelection,True)
                word = QTextEdit.ExtraSelection()
                token = QTextCursor(block)
                token.setPosition(pos+min(block.length()-1,stop.start))
                token.setPosition(pos+min(block.length()-1,stop.end),QTextCursor.KeepAnchor)
                word.cursor = token
                word.format.setForeground(QColor("#fff1c1"))
                word.format.setBackground(QColor("#704d21"))
                word.format.setFontUnderline(True)
                selections = [row,word]
            area.setExtraSelections(selections)
            self.marked[area] = tag
        if not viewport.rect().contains(rect.center()):
            return None
        return rect.center()

    def tick(self, obj, active, now):
        self.pixel = None
        if not self.plan or not self.follow.isChecked():
            return None
        if obj.visits!=self.visits:
            self.visits = obj.visits
            self.reset_plan()
        if active and self.last_time is not None:
            self.elapsed += max(0.,now-self.last_time)
        self.last_time = now if active else None
        # A longer first fixation lets the initial eye movement settle.
        index = min(len(self.plan)-1,max(0,int((self.elapsed-.18)/.40)))
        self.index = index
        self.navigation.track(self.plan[index].block)
        point = self.place(self.card.diff,active)
        if self.card.dialog.isVisible():
            self.place(self.card.full,active)
        if active and point is not None:
            proxy = self.card.graphicsProxyWidget()
            if proxy is None:
                pixel = self.card.diff.viewport().mapTo(self.card.parentWidget(),point)
            else:
                local = self.card.diff.viewport().mapTo(self.card,point)
                pixel = proxy.mapToScene(QPointF(local))
            self.pixel = (pixel.x(),pixel.y())
            return self.plan[index]
        return None
