"""Companion status strip. Keep the question legible even when previews are off."""
from html import escape
import re
from time import monotonic

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit,
                               QProgressBar, QPushButton, QSizePolicy, QVBoxLayout)

from companion_status import plain


PURPOSE = {
    "Listening":"Understand the new request before taking action.",
    "Files":"Check the existing implementation or gather context.",
    "Review":"Inspect the visual result for issues.",
    "Web":"Look for supporting information.",
    "Code":"Apply a change to the implementation.",
    "Run":"Collect output from the current command.",
    "Tests":"Check whether the current behavior meets the test expectations.",
}


def evidence(activity):
    status = activity.status
    failed = len(activity.reactions.failed)
    if failed:
        count = "1 unresolved check" if failed==1 else f"{failed} unresolved checks"
        if status.level=="failed":
            return status.evidence,"#ffab98"
        return count+("  ·  "+status.evidence if status.evidence else ""),"#ffab98"
    if status.evidence:
        colors = {"failed":"#ffab98","passed":"#7be0bc","unknown":"#ffd287"}
        return status.evidence,colors.get(status.level,"#bed5ee")
    return "No check result reported","#96adbf"


def context(activity):
    status = activity.status
    if status.result and activity.state in ("Reply","Done"):
        return "REPLY",status.result
    if activity.progress:
        text = activity.progress
        stated = re.search(r"\b(so (?:that |you |we |I )|because|to (?:verify|check|find|make|avoid|keep|prevent|confirm|ensure|see|understand|identify|test|fix|isolate|show|compare))\b",text,re.I)
        return ("WHY   ·   CHAT UPDATE" if stated else "CHAT UPDATE"),text
    if status.explanation:
        return "WHY   ·   PLAN",status.explanation
    if status.step and activity.state not in ("Done","Stopped"):
        return "CURRENT GOAL   ·   PLAN",status.step
    if activity.state in PURPOSE:
        return "LIKELY PURPOSE   ·   INFERRED",PURPOSE[activity.state]
    return "STATUS",{"Done":"Reply sent. Ready for your next request.",
                     "Reply":"Sending the reply…","Stopped":"The request was interrupted."}.get(
                         activity.state,"Waiting for a progress update from Codex.")


def waiting_caption(seconds):
    minutes, seconds = divmod(seconds, 60)
    return f"YOUR TURN   {minutes:02d}:{seconds:02d}   ·   REPLY IN CODEX"


class LiveBrief(QFrame):
    dismiss = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("brief")
        self.setStyleSheet("""
            QLabel { color:#bcd2e3; font-size:13px; }
            QLabel#now { color:#eff6ff; font-size:17px; font-weight:600; }
            QLabel#caption { color:#86c2e9; font-size:12px; font-weight:600; }
            QPushButton { background:#243b50; color:#e4edf7; padding:4px 11px;
                          border:0; border-radius:5px; font-size:13px; }
            QPushButton:hover { background:#385771; }
            QPushButton#dismiss { background:#513a22; color:#ffdfab; }
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(0,0,0,0)
        root.setSpacing(6)
        top = QHBoxLayout()
        self.status = self.label("now")
        self.emotion = self.label()
        self.link = self.label()
        self.dismiss_button = QPushButton("Dismiss")
        self.dismiss_button.setObjectName("dismiss")
        self.dismiss_button.setToolTip("Stop this alert here. No answer or approval is sent.")
        self.dismiss_button.clicked.connect(lambda: self.dismiss.emit())
        self.dismiss_button.hide()
        self.more = QPushButton("Activity && plan")
        self.more.clicked.connect(self.open_details)
        top.addWidget(self.status,1)
        for widget in (self.emotion,self.link,self.dismiss_button,self.more):
            top.addWidget(widget)
        root.addLayout(top)
        content = QHBoxLayout()
        content.setSpacing(20)
        left = QVBoxLayout()
        left.setSpacing(4)
        self.caption = self.label("caption")
        self.caption.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        left.addWidget(self.caption)
        self.progress = QPlainTextEdit()
        self.progress.setAccessibleName("Chat update or question")
        self.progress.setReadOnly(True)
        self.progress.setMinimumHeight(58)
        self.progress.setMaximumHeight(84)
        self.progress.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left.addWidget(self.progress)
        content.addLayout(left,5)
        right = QVBoxLayout()
        self.steps = self.label("caption")
        self.bar = QProgressBar()
        self.bar.setAccessibleName("Reported plan progress")
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)
        self.bar.setStyleSheet("QProgressBar {background:#294052; border:none; border-radius:2px;}"
                               "QProgressBar::chunk {background:#71d3c3; border-radius:2px;}")
        self.bar.hide()
        self.result = self.label()
        self.trail = self.label()
        self.moments = self.label()
        self.moments.setAccessibleName("Recent chat targets")
        for label in (self.steps,self.result,self.trail,self.moments):
            label.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            right.addWidget(label)
            if label is self.steps:
                right.addWidget(self.bar)
        content.addLayout(right,3)
        root.addLayout(content)
        self.details = QDialog(self)
        self.details.setWindowTitle("Quill · Activity and plan")
        self.details.resize(670,510)
        self.details.setStyleSheet("QDialog {background:#0f1b27;} QPlainTextEdit {color:#dae9f4; font-size:15px; border:none;}")
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        QVBoxLayout(self.details).addWidget(self.log)
        self.last_log = ""

    @staticmethod
    def label(name=""):
        label = QLabel()
        label.setObjectName(name)
        label.setTextFormat(Qt.PlainText)
        return label

    @staticmethod
    def line(label, text):
        label.setText(label.fontMetrics().elidedText(text,Qt.ElideRight,max(80,label.width()-3)))
        label.setToolTip("<qt>"+escape(text)+"</qt>")

    def open_details(self):
        self.log.setPlainText(self.last_log)
        self.details.show()
        self.details.raise_()

    def update_wait(self, prompt):
        # Called from the existing feed poll. Only change the caption on a
        # whole second, leaving the question and its scroll position intact.
        caption = waiting_caption(prompt.elapsed_seconds(monotonic()))
        if self.caption.text()!=caption:
            self.caption.setText(caption)

    def clear(self):
        self.details.hide()
        self.log.clear()
        self.last_log = ""
        self.progress.clear()
        self.bar.hide()
        self.dismiss_button.hide()
        for label in (self.caption,self.emotion,self.link,self.status,self.steps,self.result,self.trail,self.moments):
            label.clear()
            label.setToolTip("")

    def render(self, activity, connected, thread, alert, gaze, show_targets):
        status = activity.status
        self.more.setEnabled(connected)
        self.dismiss_button.setVisible(bool(alert))
        self.link.setStyleSheet("color:"+("#82e3c2" if connected else "#ffbf78"))
        self.link.setText("●  Live chat" if connected else "○  Offline" if thread else "○  Disconnected")
        self.link.setToolTip(f"Local thread {thread[:8]}" if thread else "No chat paired")
        title = status.now if show_targets else "Chat activity"
        caption,text = context(activity)
        result,color = evidence(activity)
        total = sum(activity.counts.values())
        steps = status.progress or f"{total} action"+("s" if total!=1 else "")+" this request"
        if status.step:
            steps += "   ·   "+status.step
        self.bar.setVisible(bool(connected and status.plan))
        if connected and status.plan:
            self.bar.setMaximum(len(status.plan))
            self.bar.setValue(sum(state=="completed" for state,_ in status.plan))
            self.bar.setToolTip(status.progress)
        if not show_targets:
            result = {"failed":"Unresolved check","passed":"Check passed","pending":"Checking…"}.get(
                status.level,"No verified result")
        moments = "   ›   ".join(activity.moments)
        if not connected:
            title,caption,steps,result,moments = "Waiting for Codex","CONNECTION","","",""
            text = ("Waiting for the paired chat file to return…" if thread else
                    "Use Select Codex chat… to connect the character to a conversation.")
        secondary = alert and alert[1] is not activity
        if alert:
            chat,other = alert
            prompt = other.status.request
            title = prompt.kind+"   ·   "+chat
            caption = "YOUR TURN   ·   REPLY IN CODEX"
            text = prompt.question
            gaze = "You   ·   waiting for a response"
            if secondary and connected:
                steps = "PRIMARY CHAT   ·   "+steps
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.status.setStyleSheet("color:#ffcb7a" if alert else "")
        self.caption.setStyleSheet("color:#ffcb7a" if alert else "")
        self.line(self.status,title)
        if alert:
            self.update_wait(prompt)
        else:
            self.caption.setText(caption)
        if self.progress.toPlainText()!=text:
            self.progress.setPlainText(text)
        self.result.setStyleSheet("color:"+color)
        self.line(self.steps,steps)
        self.line(self.result,result)
        self.line(self.trail,"LOOKING AT     "+gaze)
        if alert and connected:
            self.line(self.moments,("PRIMARY CHAT     " if secondary else "CURRENT ACTIVITY     ")+
                      (status.now if show_targets else "Chat activity"))
        else:
            self.line(self.moments,"CHAT TARGETS     "+(moments or "—"))
        if not connected:
            self.last_log = ""
            self.log.clear()
            self.details.hide()
            return
        marks = {"completed":"✓","in_progress":"●","pending":"○"}
        plan = [marks[s]+"  "+t for s,t in status.plan]
        recent = list(reversed(status.events)) if show_targets else ["Activity previews are hidden."]
        log = [title,caption,text,""]
        if secondary:
            log.extend(["PRIMARY CHAT",status.now if show_targets else "Chat activity",""])
        log.extend(["PLAN",*(plan or ["No step-by-step plan reported."]),
                    status.explanation,"","EVIDENCE",result,"","RECENT ACTIVITY",*recent])
        if alert:
            log.extend(["","LATEST UPDATE",plain(activity.progress,1000)])
        body = "\n".join(log)
        if body!=self.last_log:
            self.last_log = body
            if self.details.isVisible():
                pos = self.log.verticalScrollBar().value()
                self.log.setPlainText(body)
                self.log.verticalScrollBar().setValue(pos)
