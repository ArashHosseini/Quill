"""Opt-in, read-only status for additional local chats in this viewer session."""
from collections import deque
from time import monotonic

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QVBoxLayout, QPushButton, QSizePolicy

from chat_activity import ChatFeed, find_thread
from chat_picker import ChatPicker


class WatchPanel(QFrame):
    selected = Signal(object)

    def __init__(self):
        super().__init__()
        self.chats = {}
        self.dismissed = deque(maxlen=64)
        self.feeds = {}
        self.buttons = {}
        self.current = ""
        self.next_poll = 0.
        self.retry = 0.
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(0,0,0,0)
        self.layout_box.setSpacing(4)
        self.manage = QPushButton("Watch other chats…")
        self.manage.clicked.connect(self.configure)
        self.layout_box.addWidget(self.manage)

    def configure(self):
        picker = ChatPicker(self.window(),self.current,self.chats)
        if picker.exec():
            self.set_chats(picker.choice)
        picker.deleteLater()

    def set_chats(self, chats):
        self.chats = {uid:c for uid,c in chats.items() if uid!=self.current}
        for uid in list(self.feeds):
            if uid not in self.chats:
                self.feeds.pop(uid)
                button = self.buttons.pop(uid)
                button.hide()
                button.deleteLater()
        for uid,chat in self.chats.items():
            if uid in self.feeds:
                continue
            self.feeds[uid] = ChatFeed(find_thread(uid),summary_only=True)
            self.feeds[uid].dismissed = self.dismissed
            button = self.buttons[uid] = QPushButton()
            button.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            button.setFixedHeight(45)
            button.clicked.connect(lambda checked=False,key=uid:self.selected.emit(self.chats[key]))
            self.layout_box.addWidget(button)
            for _ in range(3):
                self.feeds[uid].poll()
        self.manage.setText(f"Watching {len(self.chats)} other chats…" if self.chats else "Watch other chats…")
        self.next_poll = 0.
        self.poll()

    def poll(self):
        now = monotonic()
        if now<self.next_poll:
            return
        self.next_poll = now+.50
        for uid,feed in self.feeds.items():
            if not feed.connected and now>=self.retry:
                feed.path = find_thread(uid)
            feed.poll()
            button = self.buttons[uid]
            status = feed.activity.status
            text,color = status.now,"#acc6db"
            if not feed.connected:
                text,color = "Offline","#91a3b2"
            elif status.request:
                text,color = "Needs your input","#ffd182"
            elif feed.activity.reactions.failed:
                text,color = "Unresolved check","#ffab99"
            elif feed.activity.state=="Done":
                text,color = "Reply sent","#89dfc2"
            title = self.chats[uid].title
            fm = button.fontMetrics()
            lines = [fm.elidedText(s,Qt.ElideRight,195).replace("&","&&") for s in (title,text)]
            if button.text()!="\n".join(lines):
                button.setText("\n".join(lines))
                button.setToolTip("Switch companion to "+title)
                button.setStyleSheet("QPushButton {text-align:left; padding-left:9px; color:"+color+
                                     "; background:#172838; border-radius:5px;} QPushButton:hover {background:#29445b;}")
        if now>=self.retry:
            self.retry = now+5

    def alert(self):
        for uid,feed in self.feeds.items():
            if feed.connected and feed.activity.status.request:
                return self.chats[uid],feed.activity
        return None
