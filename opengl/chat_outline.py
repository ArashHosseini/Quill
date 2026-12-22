"""A read-only outline of the selected conversation's visible messages."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath
import json
import math
import os
import re
from time import monotonic

from PySide6.QtCore import QEasingCurve, QEvent, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QStackedWidget, QWidget,
                               QVBoxLayout)

from team_activity import TeamDecoder, TeamEvent, TeamState
from action_graph import Action, ActionGraph, ActionTrail, action_event
from activity_details import clean
from viewport_privacy import ViewportPrivacy
from preview_data import SENSITIVE, completed_changes


def message(record):
    if not isinstance(record, dict) or record.get("type") != "response_item":
        return None
    data = record.get("payload")
    if not isinstance(data, dict) or data.get("type") != "message":
        return None
    role, phase = data.get("role"), data.get("phase")
    if role == "user" and not phase:
        label, kind = "You", "input_text"
    elif role == "assistant" and phase in ("commentary", "final_answer"):
        label, kind = ("Update" if phase == "commentary" else "Reply"), "output_text"
    else:
        return None
    parts = data.get("content")
    if not isinstance(parts, list):
        return None
    lines = []
    for part in parts:
        if not isinstance(part, dict) or part.get("type") != kind:
            continue
        value = part.get("text")
        if not isinstance(value, str) or not value.strip():
            continue
        if label == "You" and value.startswith("<send_user_message_question_reply>"):
            try:
                replies = json.loads(value.split(">",1)[1].split("</",1)[0])
                value = "\n".join(r["answer"] for r in replies if isinstance(r,dict)
                                  and isinstance(r.get("answer"),str))
            except (ValueError,TypeError):
                continue
        if label == "You" and value.startswith(("# Files mentioned by the user:", "# Response annotations:")) and "## My request:" in value:
            value = value.split("## My request:", 1)[1]
        if value.lstrip().startswith(("<environment_context", "<permissions ", "<app-context",
                                     "<user_instructions", "<system-reminder", "<turn_aborted",
                                     "<skills_instructions", "<send_user_message_question_reply",
                                     "# AGENTS.md instructions", "::")):
            continue
        # Apply the viewer's credential filter to each line without truncating long replies.
        for line in value.strip().splitlines():
            if re.search(r'(?i)(?:/(?:home|Users|run/media|tmp|mnt|var|usr)/|[a-z]:[\\/]|'
                         r'~[\\/]|GeForce|Radeon|\bRTX\s+\d{3,4}\b)',line):
                lines.append("[Local detail hidden]")
            else:
                lines.append(clean(line))
    body = "\n".join(lines).strip()
    if not body:
        return None
    try:
        stamp = datetime.fromisoformat(record["timestamp"]).astimezone().strftime("%b %d · %H:%M")
    except (ValueError, KeyError, TypeError, OSError):
        stamp = ""
    return label, body, stamp


@dataclass(frozen=True)
class TurnStarted:
    turn_id: str


@dataclass(frozen=True)
class FileChanges:
    turn_id: str
    files: tuple
    operation: str = ""


# A shell save has no FileChange event. Recognize a single literal heredoc
# write only when the command completed successfully, including its delimiter.
HEREDOC_WRITE = re.compile(
    r"""\s*cat\s*(?:1)?(>>?)\s*(?:'([^'\n]+)'|"([^"$`\\\n]+)"|([\w./-]+))"""
    r"""\s*<<\s*(['"]?)([A-Za-z_]\w*)\5[ \t]*\r?\n(?:[\s\S]*?\n)?\6[ \t]*(?:\r?\n)?\Z""")


def recorded_write(item):
    command = item.get("command")
    if item.get("status") != "completed" or item.get("exit_code") != 0 or not isinstance(command,list):
        return None
    if len(command) != 3 or command[1] not in ("-c","-lc") or not isinstance(command[2],str):
        return None
    match = HEREDOC_WRITE.fullmatch(command[2])
    if not match:
        return None
    # An earlier closing delimiter would allow unrelated subsequent commands.
    if match[6] in command[2].splitlines()[1:-1]:
        return None
    name = next(part for part in match.group(2,3,4) if part)
    path = PurePosixPath(str(item.get("cwd") or "").replace(chr(92),"/")) / name
    return {str(path): {"type":"append" if match[1]==">>" else "write"}}


def history_entry(record):
    if not isinstance(record, dict):
        return None
    if record.get("type") == "response_item":
        data = record.get("payload")
        return (action_event(data) or message(record)) if isinstance(data,dict) else None
    if record.get("type") != "event_msg":
        return None
    data = record.get("payload")
    if not isinstance(data, dict):
        return None
    kind = data.get("type")
    turn_id = data.get("turn_id") or ""
    if kind == "task_started" and isinstance(turn_id, str) and turn_id:
        return TurnStarted(turn_id)
    changes = completed_changes(data)
    item = data.get("item")
    if not changes and kind=="item_completed" and isinstance(item,dict) and item.get("type")=="CommandExecution":
        changes = recorded_write(item)
    if not changes:
        return None
    operation = (item.get("id") if isinstance(item,dict) else None) or data.get("call_id") or ""
    files = []
    for path, change in changes.items():
        if not isinstance(change, dict) or not isinstance(path, str):
            continue
        moved = change.get("move_path")
        destination = moved if isinstance(moved, str) and moved else path
        normalized = destination.replace(chr(92), "/")
        name = PurePosixPath(normalized).name
        if not name or name.startswith(".") or SENSITIVE.search(normalized) or not name.isprintable():
            continue
        action = {"add":"Added", "delete":"Deleted", "update":"Modified",
                  "append":"Appended", "write":"Written"}.get(change.get("type"), "Changed")
        files.append((normalized, name, "Renamed" if moved else action))
    return FileChanges(turn_id, tuple(files),operation if isinstance(operation,str) else "") if files else None


def read_batch(path, identity, offset, decoder=None):
    """Scan on a worker; wait for a complete newline before consuming a live row."""
    entries = []
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        key = (info.st_dev, info.st_ino)
        reset = key != identity or info.st_size < offset
        if reset and decoder is not None:
            decoder.calls.clear()
            decoder.parent = path.stem[-36:]
        offset = 0 if reset else offset
        stream.seek(offset)
        deadline = monotonic() + 0.08
        while monotonic() < deadline and len(entries) < 900:
            line = stream.readline()
            if not line.endswith(b"\n"):
                break
            offset = stream.tell()
            prefix = line[:600]
            if not (any(key in prefix for key in (b'"function_call"',b'"function_call_output"',
                    b'"custom_tool_call"',b'"custom_tool_call_output"',b'"web_search_call"')) or b'"message"' in prefix or b'"FileChange"' in prefix or
                    (b'"CommandExecution"' in prefix and b'cat' in line[:1000]) or
                    b'"patch_apply_end"' in prefix or b'"task_started"' in prefix or
                    (decoder is not None and any(marker in prefix for marker in
                     (b'"collab_', b'"sub_agent_activity"', b'"SubAgentActivity"', b'"CollabAgentToolCall"',
                      b'"turn_aborted"', b'"task_complete')))):
                continue
            try:
                record = json.loads(line)
                if decoder is not None:
                    team = decoder.decode(record)
                    if team:
                        entries.append(team)
                entry = history_entry(record)
            except (ValueError, RecursionError):
                continue
            if entry:
                entries.append(entry)
    return key, offset, reset, entries


def read_outline(path, identity, offset, decoder):
    batch = read_batch(path,identity,offset,decoder)
    return (*batch,decoder.goal_for(path))


class TurnStack(QWidget):
    moved = Signal(int)
    opened = Signal()
    picked = Signal(int)
    footprintChanged = Signal()

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Conversation cards")
        self.setToolTip("Scroll through messages. Click a card to read it and see the files changed in its turn.")
        self.cards = []
        self.position = 0.0
        self.hit_regions = []
        self.remainder = 0
        self.empty_text = "Connect a chat"
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(190)
        self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.motion.valueChanged.connect(self.place)

    def place(self, position):
        self.position = float(position)
        self.footprintChanged.emit()
        self.update()

    def display(self, cards, index, animate):
        self.cards = cards
        old = self.position
        self.motion.stop()
        if animate and 0 < abs(index-old) <= 6:
            self.motion.setStartValue(old)
            self.motion.setEndValue(float(index))
            self.motion.start()
        else:
            self.place(index)

    def wheelEvent(self, event):
        pixels = event.pixelDelta().y()
        self.remainder += pixels if pixels else event.angleDelta().y()
        step = 38 if pixels else 120
        count = int(self.remainder / step)
        if count:
            self.remainder -= count * step
            self.moved.emit(-count)
        event.accept()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Up,Qt.Key_Down):
            self.moved.emit(-1 if event.key()==Qt.Key_Up else 1)
        elif event.key() in (Qt.Key_Return,Qt.Key_Enter,Qt.Key_Space):
            self.opened.emit()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if event.button()==Qt.LeftButton:
            for rect, index in reversed(self.hit_regions):
                if rect.contains(event.position()):
                    self.picked.emit(index)
                    return
        super().mousePressEvent(event)

    def layers(self):
        width = self.width()-18
        height = min(150, self.height()*.48)
        lift = min(25,max(5,(self.height()-height-22)/6))
        top = (self.height()-height+5*lift)/2
        front = math.ceil(self.position)
        for index in range(max(0,front-6),min(len(self.cards),front+1)):
            depth = self.position-index
            scale = 1/(1+.049*max(0,depth))
            w,h = width*scale,height*scale
            y = top - lift*depth if depth>=0 else top - depth*height*.8
            rect = QRectF((self.width()-w)/2,y,w,h)
            yield index, depth, scale, lift, rect

    def footprint(self):
        shape = QRegion()
        for _, _, scale, _, rect in self.layers():
            path = QPainterPath()
            path.addRoundedRect(rect.adjusted(-1,-1,1,4), 14*scale, 14*scale)
            shape |= QRegion(path.toFillPolygon().toPolygon())
        return shape

    def paintEvent(self, event):
        self.hit_regions = []
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if not self.cards:
            painter.setBrush(QColor(27,38,51,220))
            painter.setPen(QPen(QColor("#8194a2"),1))
            rect = self.rect().adjusted(7,self.height()-40,-7,-3)
            painter.drawRoundedRect(rect,12,12)
            painter.setPen(QColor("#eff5fa"))
            painter.drawText(rect,Qt.AlignCenter,self.empty_text)
            return
        for index,depth,scale,lift,rect in self.layers():
            self.hit_regions.append((rect,index))
            painter.setOpacity(min(1,max(0,1+depth)) if depth<0 else max(.15,1-.115*depth))
            radius = 14*scale
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0,4,10,75))
            painter.drawRoundedRect(rect.translated(0,4),radius,radius)
            glass = QLinearGradient(rect.topLeft(),rect.bottomRight())
            glass.setColorAt(0,QColor(70,87,104,245))
            glass.setColorAt(1,QColor(27,38,51,246))
            painter.setBrush(glass)
            painter.setPen(QPen(QColor(181,205,221,160 if depth<.6 else 100),1))
            painter.drawRoundedRect(rect,radius,radius)
            entry, latest, files = self.cards[index]
            role,request,stamp = entry
            margin = 12*scale
            inner = rect.adjusted(margin,0,-margin,0)
            font = QFont(self.font())
            font.setPixelSize(max(9,round(10*scale)))
            font.setWeight(QFont.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor("#c8dbe5"))
            header = role + ("  ·  Latest" if latest else ("  ·  "+stamp if stamp else ""))
            if depth >= .9:
                header = " ".join(request.split())
            painter.drawText(QRectF(inner.x(),rect.y()+2,inner.width(),lift-2),
                             Qt.AlignVCenter, painter.fontMetrics().elidedText(header,Qt.ElideRight,int(inner.width())))
            if depth >= .9:
                continue
            font.setPixelSize(12)
            font.setWeight(QFont.Normal)
            painter.setFont(font)
            painter.setPen(QColor("#f5f8fb"))
            body = inner.adjusted(0,lift+2,0,-23)
            painter.save()
            painter.setClipRect(body)
            painter.drawText(body,Qt.AlignTop | Qt.TextWordWrap," ".join(request.split())[:300])
            painter.restore()
            font.setPixelSize(10)
            font.setWeight(QFont.Normal)
            painter.setFont(font)
            painter.setPen(QColor("#c4d5e0"))
            footer = f"{files} file{'s' if files != 1 else ''} changed   ·   Open  ›" if files else "Open message  ›"
            painter.drawText(inner.adjusted(0,0,0,-10),Qt.AlignLeft | Qt.AlignBottom,footer)
        painter.end()


class ChatOutline(QFrame):
    def __init__(self, view, privacy=None):
        super().__init__(view)
        self.privacy = privacy or ViewportPrivacy()
        self.setObjectName("chatOutline")
        self.view = view
        self.graph = ActionGraph(view,self.privacy)
        self.graph.picked.connect(self.open_context)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setProperty("expanded",False)
        self.setStyleSheet("""
            QFrame#chatOutline, QStackedWidget, QWidget#turnStack {background:transparent;border:0}
            QWidget#turnStack {font-size:11px}
            QFrame#chatOutline[expanded="true"] {background:rgba(27,39,52,244);border:1px solid #8da6b6;border-radius:14px}
            QFrame#chatOutline QLabel {color:#b6c8d5;font-size:10px}
            QFrame#chatOutline QLabel#outlineTitle {color:#eff5fa;font-size:13px;font-weight:600}
            QPlainTextEdit,QLineEdit {font-size:11px;color:#eef5fb;background:rgba(9,15,23,105);border:1px solid #384752;border-radius:8px;padding:5px}
            QPushButton {font-size:10px;background:#32404e;color:#edf4fa;border:0;border-radius:7px;padding:5px 8px}
            QPushButton:disabled {color:#74818d}
        """)
        self.outer = layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        header = QHBoxLayout()
        title = QLabel("Chat history")
        title.setObjectName("outlineTitle")
        header.addWidget(title)
        header.addStretch()
        close = QPushButton("×")
        close.setAccessibleName("Close chat history")
        header.addWidget(close)
        layout.addLayout(header)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search messages")
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        self.pages = QStackedWidget()
        self.stack = TurnStack()
        self.stack.setObjectName("turnStack")
        self.reader = QPlainTextEdit()
        self.reader.setReadOnly(True)
        self.reader.setAccessibleName("Selected turn")
        self.pages.addWidget(self.stack)
        self.pages.addWidget(self.reader)
        layout.addWidget(self.pages,1)
        self.back = QPushButton("‹  Back to cards")
        self.back.clicked.connect(self.show_cards)
        layout.addWidget(self.back)
        self.status = QLabel()
        self.status.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.status)
        nav = QHBoxLayout()
        self.older,self.newer,self.latest = QPushButton("‹"),QPushButton("›"),QPushButton("Latest")
        for button,label in ((self.older,"Older message"),(self.newer,"Newer message"),(self.latest,"Return to latest message")):
            button.setAccessibleName(label)
            button.setToolTip(label)
        nav.addWidget(self.older)
        nav.addWidget(self.latest,1)
        nav.addWidget(self.newer)
        layout.addLayout(nav)
        self.detail_controls = (title,close,self.search,self.back,self.status,self.older,self.newer,self.latest)
        self.stack.picked.connect(self.pick_turn)
        self.stack.footprintChanged.connect(self.update_mask)
        view.installEventFilter(self)
        self.older.clicked.connect(lambda: self.move_by(-1))
        self.newer.clicked.connect(lambda: self.move_by(1))
        self.latest.clicked.connect(self.follow_latest)
        self.stack.moved.connect(self.move_by)
        self.stack.opened.connect(self.open_turn)
        self.toggle = QPushButton("Chat history")
        self.toggle.setCheckable(True)
        self.toggle.toggled.connect(self.slide)
        close.clicked.connect(self.toggle.click)
        self.search.textChanged.connect(self.refresh_cards)
        self.executor = ThreadPoolExecutor(max_workers=1,thread_name_prefix="chat-outline")
        self.future = None
        self.generation = 0
        self.path = None
        self.timer = QTimer(self)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.poll)
        self.clear()
        self.hide()

    def clear(self):
        self.decoder = TeamDecoder()
        self.team = TeamState()
        self.graph.show_team([])
        self.identity,self.offset = None,0
        self.turns = []
        self.files = []
        self.messages = []
        self.trails = []
        self.calls = {}
        self.turn_ids = {}
        self.active_id = ""
        self.visible = []
        self.selected = None
        self.following = True
        self.reader.clear()
        self.show_cards()
        self.search.clear()
        self.refresh_cards()

    def bind(self,path):
        if self.path != path:
            self.generation += 1
            self.path = path
            self.clear()

    def privacy_changed(self):
        self.search.setText("")
        self.search.setVisible(self.pages.currentWidget() is self.reader and not self.privacy.enabled)
        self.refresh_cards()
        if self.pages.currentWidget() is self.stack:
            self.reader.clear()

    def slide(self,opened):
        self.setVisible(opened)
        if opened:
            self.position_card()
            self.raise_()
            self.timer.start()
            self.poll()
        else:
            self.timer.stop()
            self.graph.hide()

    def eventFilter(self, obj, event):
        if obj is self.view and event.type() == QEvent.Resize:
            self.position_card()
        return False

    def position_card(self):
        w,h = self.view.width(),self.view.height()
        expanded = self.pages.currentWidget() is self.reader
        width = min(max(1,w-16),min(380,max(248,int(.41*w))) if expanded else min(252,max(162,int(.235*w))))
        height = min(max(1,h-16),min(470,max(230,int(.56*h))) if expanded else min(248,max(140,int(.33*h))))
        self.setGeometry(8,max(0,h-height-8),width,height)
        gap = min(44,max(18,round(h*.055)))
        graph_height = min(265,int(h*.34),max(0,self.y()-gap-8))
        self.graph.setGeometry(self.x()+6,self.y()-graph_height-gap,width-12,graph_height)
        self.graph.setVisible(self.isVisible() and graph_height>=50 and
                              (bool(self.graph.trail and self.graph.trail.rows) or self.graph.has_team()))
        self.outer.activate()
        self.pages.layout().activate()
        self.update_mask()

    def update_mask(self):
        if self.pages.currentWidget() is self.reader:
            self.clearMask()
        else:
            offset = self.stack.mapTo(self,self.stack.rect().topLeft())
            region = (self.stack.footprint() if self.stack.cards else
                      QRegion(self.stack.rect().adjusted(6,self.stack.height()-41,-6,-2))).translated(offset)
            if region != self.mask():
                self.setMask(region)

    def set_expanded(self, expanded):
        self.pages.setCurrentWidget(self.reader if expanded else self.stack)
        self.setProperty("expanded",expanded)
        self.style().unpolish(self)
        self.style().polish(self)
        for widget in self.detail_controls:
            widget.setVisible(expanded)
        self.search.setVisible(expanded and not self.privacy.enabled)
        self.outer.setSpacing(5 if expanded else 0)
        margin = 10 if expanded else 0
        self.outer.setContentsMargins(margin,margin,margin,margin)
        self.position_card()

    def show_cards(self):
        self.set_expanded(False)
        if not self.visible and self.search.text():
            self.search.clear()
        self.stack.setFocus()

    def pick_turn(self, index):
        if 0 <= index < len(self.visible):
            self.selected = self.visible[index]
            self.reader.clear()
            self.present(False)
            self.open_turn()

    def open_context(self,index):
        if index not in self.visible and self.search.text():
            self.search.clear()
        if index in self.visible:
            self.pick_turn(self.visible.index(index))

    def open_turn(self):
        if self.selected is None:
            return
        self.following = False
        self.set_expanded(True)
        self.refresh_reader()
        self.raise_()

    def refresh_reader(self):
        turn_index,local = self.messages[self.selected]
        turn = self.privacy.turn(self.turns[turn_index])
        ordered = [turn[local]] + [entry for i,entry in enumerate(turn) if i!=local]
        text = "\n\n".join(f"{role}  {stamp}".rstrip()+"\n"+body for role,body,stamp in ordered)
        files = self.files[turn_index]
        rows = []
        for key,(name,action) in files.items():
            label = self.privacy.alias("Files",key) if self.privacy.enabled else name
            rows.append(f"{label}   ·   {action}")
        heading = f"Files changed ({len(rows)})" if rows else "No recorded file changes"
        text = "\n".join([heading,*rows]) + "\n\n" + text
        if self.reader.toPlainText()!=text:
            bar = self.reader.verticalScrollBar()
            position = bar.value()
            self.reader.setPlainText(text)
            bar.setValue(position)

    def move_by(self,step):
        if self.selected is None:
            return
        index = self.visible.index(self.selected)
        self.following = False
        self.selected = self.visible[min(max(0,index+step),len(self.visible)-1)]
        self.present(True)

    def follow_latest(self):
        self.following = True
        self.search.clear()
        self.refresh_cards()

    def refresh_cards(self):
        query = self.search.text().strip().casefold()
        self.visible = [i for i,(turn,local) in enumerate(self.messages)
                        if not query or query in self.turns[turn][local][1].casefold()
                        or (local==0 and any(query in name.casefold() for name,_ in self.files[turn].values()))]
        if self.following or self.selected not in self.visible:
            self.selected = self.visible[-1] if self.visible else None
        self.present(False)

    def present(self,animate):
        index = self.visible.index(self.selected) if self.selected is not None else -1
        cards = []
        for i in self.visible:
            turn,local = self.messages[i]
            entry = self.privacy.turn([self.turns[turn][local]])[0]
            cards.append((entry,i==len(self.messages)-1,len(self.files[turn])))
        self.stack.display(cards,index,animate)
        trail = self.trails[self.messages[self.selected][0]] if self.selected is not None else None
        self.graph.show_team(self.team.summary(self.privacy.enabled))
        self.graph.display(trail)
        self.position_card()
        self.older.setEnabled(index>0)
        self.newer.setEnabled(0<=index<len(self.visible)-1)
        if index>=0:
            self.status.setText(f"Message {self.selected+1} of {len(self.messages)}")
            self.stack.setAccessibleDescription(self.status.text())
            if self.pages.currentWidget() is self.reader:
                self.refresh_reader()
        else:
            self.reader.clear()
            self.status.setText("No matching messages" if self.search.text() else
                                "Waiting for messages…" if self.path else "Connect a chat")
            self.stack.empty_text = self.status.text()

    def append_entry(self, entry):
        if isinstance(entry, TeamEvent):
            for label,private in self.team.apply(entry):
                self.append_entry(Action("",label,"team",private))
        elif isinstance(entry, TurnStarted):
            self.active_id = entry.turn_id
        elif isinstance(entry, FileChanges):
            index = self.turn_ids.get(entry.turn_id) if entry.turn_id else len(self.turns)-1
            if index is not None and index >= 0:
                for key,name,action in entry.files:
                    self.files[index][key] = (name, action)
                    self.trails[index].file_change(entry.operation,key,name,action)
        elif isinstance(entry,Action) and entry.phase=="end":
            index = self.calls.pop(entry.key,None)
            if index is not None:
                self.trails[index].append(entry)
        else:
            is_message = not isinstance(entry,Action)
            if self.active_id:
                index = self.turn_ids.setdefault(self.active_id,len(self.turns))
            elif not self.turns or (is_message and entry[0]=="You"):
                index = len(self.turns)
            else:
                index = len(self.turns)-1
            if index == len(self.turns):
                self.turns.append([])
                self.files.append({})
                self.trails.append(ActionTrail())
            if is_message:
                self.messages.append((index,len(self.turns[index])))
                self.turns[index].append(entry)
                self.trails[index].message(entry[0],len(self.messages)-1)
            else:
                self.trails[index].append(entry)
                if entry.phase=="start":
                    self.calls[entry.key] = index

    def poll(self):
        if self.future is not None:
            if not self.future.done():
                return
            future,self.future = self.future,None
            if self.submitted==self.generation:
                try:
                    self.identity,self.offset,reset,entries,goal = future.result()
                except OSError:
                    self.status.setText("Chat history is unavailable.")
                else:
                    if reset:
                        self.team = TeamState()
                        self.turns.clear()
                        self.files.clear()
                        self.messages.clear()
                        self.trails.clear()
                        self.calls.clear()
                        self.turn_ids.clear()
                        self.active_id = ""
                        self.selected = None
                    goal_changed = goal != self.team.goal
                    self.team.goal = goal
                    for entry in entries:
                        self.append_entry(entry)
                    if reset or goal_changed or any(not isinstance(entry,Action) for entry in entries):
                        self.refresh_cards()
                    elif entries and self.selected is not None:
                        trail = self.trails[self.messages[self.selected][0]]
                        self.graph.display(trail)
        if self.path and self.toggle.isChecked():
            self.submitted = self.generation
            self.future = self.executor.submit(read_outline,self.path,self.identity,self.offset,self.decoder)
