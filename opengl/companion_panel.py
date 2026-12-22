"""Local companion connection, public progress caption and projected targets."""
from pathlib import Path
from time import monotonic, time

from PySide6.QtCore import QSettings, Qt, QTimer, QSignalBlocker, Signal
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QVBoxLayout,
                               QComboBox, QPushButton, QSpinBox, QSizePolicy, QMessageBox, QSlider)

from chat_activity import ChatFeed, find_thread
from chat_catalog import local_chats
from chat_picker import ChatPicker
from PySide6.QtWidgets import QToolTip
from chat_outline import ChatOutline
from companion_watch import WatchPanel
from live_brief import LiveBrief
from companion import LiveCompanion
from preview_data import project_root
from reactions import BASE, QuietPause
from preview_cards import PreviewDeck
from companion_run import LivePipe


def pairing():
    # Keep one local preference per workspace. Do not copy the log into the project.
    settings = QSettings("Quill", "Viewer")
    settings.beginGroup(str(Path(__file__).resolve().parent))
    return settings


def pair_chat(thread):
    path = find_thread(thread) if thread else None
    if thread and not path:
        raise ValueError("This local Codex chat could not be found.")
    settings = pairing()
    if thread:
        settings.setValue("companionThread", thread)
    else:
        settings.remove("companionThread")
    settings.sync()
    return path


class CompanionPanel(QFrame):
    viewport_status = Signal(str,bool,str)
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.deck = PreviewDeck(view)
        self.outline = ChatOutline(view,self.deck.privacy)
        self.deck.history = self.outline
        self.chat_controls = QFrame()
        chat_layout = QVBoxLayout(self.chat_controls)
        chat_layout.setContentsMargins(0,0,0,0)
        chat_layout.setSpacing(4)
        self.choose_chat = QPushButton("Select Codex chat…")
        self.choose_chat.clicked.connect(self.pick_chat)
        chat_layout.addWidget(self.choose_chat)
        self.chat_name = QLabel()
        self.chat_name.setTextFormat(Qt.PlainText)
        self.chat_name.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.chat_name.setStyleSheet("color:#b4dff3; font-size:13px")
        chat_layout.addWidget(self.chat_name)
        self.watch = WatchPanel()
        self.watch.selected.connect(self.switch_chat)
        chat_layout.addWidget(self.watch)
        self.current_chat = None
        self.alert = None
        self.memory_controls = QFrame()
        controls = QVBoxLayout(self.memory_controls)
        controls.setContentsMargins(0,0,0,0)
        self.recall = QComboBox()
        self.recall.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.recall.setMinimumContentsLength(12)
        self.recall.setAccessibleName("Recall an object")
        self.recall.setToolTip("Bring a remembered object back onto the monitor.")
        self.recall.activated.connect(self.select_memory)
        controls.addWidget(self.recall)
        sizing = QHBoxLayout()
        self.width_label = QLabel()
        self.card_width = QSlider(Qt.Horizontal)
        self.card_width.setAccessibleName("Card width")
        self.card_width.setToolTip("Preferred size of the active card on the glass monitor")
        self.card_width.setRange(22,42)
        self.card_width.valueChanged.connect(self.resize_cards)
        self.card_width.setValue(pairing().value("companionWidth",32,int))
        self.card_width.sliderReleased.connect(self.save_width)
        sizing.addWidget(self.width_label)
        sizing.addWidget(self.card_width,1)
        controls.addLayout(sizing)
        options = QHBoxLayout()
        self.lifetime = QSpinBox()
        self.lifetime.setRange(5,120)
        self.lifetime.setValue(22)
        self.lifetime.setPrefix("Lifetime ")
        self.lifetime.setSuffix(" s")
        self.lifetime.setToolTip("Typical visible lifetime. Completed tasks fade sooner.")
        self.lifetime.valueChanged.connect(self.change_lifetime)
        options.addWidget(self.lifetime)
        forget = QPushButton("Forget all")
        forget.setToolTip("Remove remembered objects from this viewer session.")
        forget.clicked.connect(self.deck.clear)
        options.addWidget(forget)
        controls.addLayout(options)
        self.menu_key = None
        self.live = LivePipe()
        self.show_targets = True
        self.feed = None
        self.timer = QTimer(self)
        self.timer.setInterval(180)
        self.timer.timeout.connect(self.refresh)
        self.setObjectName("companion")
        self.activity_window = QDialog(view.window())
        self.activity_window.setWindowTitle("Quill · Chat activity")
        self.activity_window.resize(720,230)
        self.activity_window.setStyleSheet("QDialog {background:#101923;}")
        layout = QVBoxLayout(self.activity_window)
        self.brief = LiveBrief()
        self.brief.dismiss.connect(self.dismiss_alert)
        layout.addWidget(self.brief)
        self.link = self.brief.link
        self.status = self.brief.status
        self.progress = self.brief.progress
        self.moments = self.brief.moments
        self.trail = self.brief.trail
        self.hide()

    def resize_cards(self,value):
        self.width_label.setText(f"Card width  {value}%")
        self.deck.width_percent = value

    def save_width(self):
        pairing().setValue("companionWidth",self.card_width.value())

    def change_lifetime(self, value):
        memory = self.deck.memory
        if memory:
            now = self.view.elapsed
            for obj in memory.items.values():
                if obj.release>now and obj.kind!="Moment":
                    obj.release = now+(obj.release-now)*value/memory.seconds
                    obj.span *= value/memory.seconds
            memory.seconds = value

    def set_privacy(self, enabled):
        privacy = self.deck.privacy
        if privacy.enabled == enabled:
            return
        privacy.enabled = enabled
        privacy.names.clear()
        self.deck.stop_video()
        QToolTip.hideText()
        # Even cards already fading out and detached readers must switch before
        # the next viewport grab. Keep the underlying gaze memory and playback.
        for key in list(self.deck.cards):
            self.deck.drop(key)
        self.outline.privacy_changed()
        self.deck.layout()
        if self.feed:
            self.update_viewport_status(self.feed.connected)
        self.menu_key = None
        self.sync_memory()

    def select_memory(self, index):
        key = self.recall.itemData(index)
        if key:
            self.deck.recall(key)
        self.recall.setCurrentIndex(0)

    def sync_memory(self):
        memory = self.deck.memory
        signature = (memory,memory.revision if memory else 0)
        if signature == self.menu_key or self.recall.view().isVisible():
            return
        self.menu_key = signature
        objects = [o for o in reversed(memory.items.values()) if o.kind!="Moment"] if memory else []
        with QSignalBlocker(self.recall):
            self.recall.clear()
            self.recall.addItem(f"Recall an object   ·   {len(objects)}")
            for obj in objects:
                name = self.deck.privacy.alias(obj.kind,obj.name) if self.deck.privacy.enabled else obj.name
                label = ("◆  " if obj.pinned else "")+("Edit   ·   " if obj.kind=="Code" else "")+name
                if not self.deck.privacy.enabled and obj.kind in ("Run","Tests") and hasattr(obj.data,"status"):
                    label += "   ·   "+obj.data.status
                self.recall.addItem(label,obj.key)
                self.recall.setItemData(self.recall.count()-1,label,Qt.ToolTipRole)

    def set_targets(self, enabled):
        self.show_targets = enabled
        self.memory_controls.setVisible(enabled and self.feed is not None)
        self.deck.enable(enabled and self.feed is not None and self.feed.connected)
        if not enabled:
            self.live.close()

    def show_expression(self, name):
        if self.feed is not None:
            self.brief.emotion.setText(name)

    def pick_chat(self):
        dialog = ChatPicker(self.window(),self.thread)
        try:
            if dialog.exec() and self.feed is not None:
                self.switch_chat(dialog.choice)
        finally:
            dialog.deleteLater()

    def switch_chat(self, chat):
        thread = chat.id if chat else ""
        if thread and thread == self.thread and self.feed.connected:
            self.display_chat(chat)
            return
        # Resolve the new feed before dropping a working connection.
        try:
            path = pair_chat(thread)
        except ValueError as exc:
            QMessageBox.warning(self.window(),"Chat unavailable",str(exc))
            return
        watched = self.watch.chats.copy()
        if thread in watched:
            watched.pop(thread)
            if self.current_chat:
                watched[self.thread] = self.current_chat
        history_open = self.outline.toggle.isChecked()
        self.stop(keep_watches=bool(thread))
        self.watch.current = thread
        self.watch.set_chats(watched if thread else {})
        self.view.performance.react("Ready",self.view.elapsed)
        self.start(ChatFeed(path),chat)
        self.outline.toggle.setChecked(history_open)

    def dismiss_alert(self):
        if self.alert:
            _,activity = self.alert
            for feed in (self.feed,*self.watch.feeds.values()):
                if feed.activity is activity:
                    feed.dismiss_request()
                    break
            self.watch.next_poll = 0.
            self.last = None
            self.refresh()

    def display_chat(self, chat):
        self.current_chat = chat
        self.watch.current = self.thread
        self.watch.setVisible(bool(self.thread))
        title = chat.title if chat else self.thread or "No chat selected"
        self.chat_name.setText(self.chat_name.fontMetrics().elidedText(title,Qt.ElideRight,218))
        self.chat_name.setToolTip(f"{title}\n{chat.project}\n{self.thread}" if chat else title)

    def start(self, feed=None, chat=None):
        self.quiet = QuietPause()
        self.thread = pairing().value("companionThread", "", str)
        if self.thread and chat is None:
            chat = next((c for c in local_chats() if c.id==self.thread),None)
        self.display_chat(chat)
        self.chat_controls.show()
        self.deck.project = project_root(chat.project) if chat else None
        self.feed = feed or ChatFeed(find_thread(self.thread))
        self.outline.bind(self.feed.path)
        self.feed.dismissed = self.watch.dismissed
        self.feed.details.root = self.deck.project
        self.last = None
        self.retry = monotonic()+4
        self.set_targets(self.show_targets)
        # Catch up only the bounded initial tail, without animating old events.
        for _ in range(3):
            self.feed.poll()
        self.refresh()
        # When joining work in progress, surface its latest available result
        # immediately. Reading the cached card never repeats a tool or URL.
        activity = self.feed.activity
        memory = self.deck.memory
        if (memory and self.feed.path and self.view.playback.isActive()
                and activity.state in ("Run","Tests","Files","Review","Code")):
            try:
                recent = time()-self.feed.path.stat().st_mtime < memory.seconds
            except OSError:
                recent = False
            if recent:
                latest = memory.items.get(self.deck.latest_key)
                if latest:
                    memory.attend(latest.key,self.view.elapsed)
        self.timer.start()

    def stop(self, keep_watches=False):
        self.timer.stop()
        self.quiet = None
        if not keep_watches:
            self.watch.set_chats({})
            self.watch.dismissed.clear()
        self.current_chat = None
        self.alert = None
        if isinstance(self.view.performance, LiveCompanion):
            self.view.performance.attention.contact = False
        self.live.close()
        self.deck.enable(False)
        self.outline.toggle.setChecked(False)
        self.outline.hide()
        self.outline.bind(None)
        self.chat_controls.hide()
        self.memory_controls.hide()
        self.sync_memory()
        self.hide()
        self.feed = None
        self.last = None
        self.event = None
        self.brief.clear()
        self.activity_window.hide()
        self.viewport_status.emit("",False,"")

    def refresh(self):
        v = self.view
        if not isinstance(v.performance, LiveCompanion) or self.feed is None:
            return
        if not v.playback.isActive():
            self.link.setText("Ⅱ  Paused")
            self.viewport_status.emit("Ⅱ  Paused",False,"")
            self.last = None
            return
        if not self.feed.connected and self.thread and monotonic() >= self.retry:
            self.feed.path = find_thread(self.thread)
            self.retry = monotonic()+4
        self.outline.bind(self.feed.path)
        self.feed.poll()
        self.watch.poll()
        a = self.feed.activity
        connected = self.feed.connected
        self.deck.enable(self.show_targets and connected)
        if self.deck.enabled:
            self.live.open(self.thread)
            for category, item in self.live.poll().items():
                if a.state != category and item.status == "Running":
                    a.accept(category, item)
                else:
                    a.accept("Detail", (category, item))
        else:
            self.live.close()
            a.references = frozenset()
            a.history.clear()
            a.previews.clear()
        if self.deck.memory:
            self.deck.memory.seconds = self.lifetime.value()
        self.deck.refresh(a)
        if self.live.video_request is not None:
            filename, self.live.video_request = self.live.video_request, None
            self.deck.open_video(filename)
        self.sync_memory()
        self.alert = None
        if connected and a.status.request:
            title = self.current_chat.title if self.current_chat else "Selected chat"
            self.alert = title,a
        else:
            other = self.watch.alert()
            if other:
                self.alert = other[0].title,other[1]
        action = a.state if connected else "Ready"
        cue = a.reactions.current if connected else BASE["Ready"]
        target = v.performance.attention.fixation(v.elapsed)
        thinking = self.quiet.active(a,v.elapsed,connected and not self.alert,
                                     target is not None and target.kind!="Moment")
        if self.alert:
            action,cue = "Input",BASE["Input"]
        elif self.deck.video_playing():
            action,cue = "Review",BASE["Review"]
        elif thinking:
            action,cue = "Thinking",BASE["Thinking"]
        event = (a, a.request, action, cue, connected)
        if event != getattr(self, "event", None):
            self.event = event
            v.performance.react(action, v.elapsed, cue)
            if connected or self.alert:
                print(f"Companion · {action} · {cue.title} · {v.performance.emotion}", flush=True)
        reading = v.performance.reading
        alert_key = (self.alert[0],self.alert[1].status.request) if self.alert else None
        key = (a,a.revision,connected,v.performance.look,v.performance.emotion,reading,alert_key,
               self.deck.enabled,self.view.width(),self.deck.privacy.enabled)
        if key == self.last:
            if self.alert:
                self.brief.update_wait(self.alert[1].status.request)
                self.update_viewport_status(connected)
            return
        self.last = key
        self.show_expression(v.performance.emotion)
        memory = self.deck.memory
        obj = memory.items.get(v.performance.look) if memory else None
        name = "Viewer"
        if v.performance.emotion=="Thinking":
            name = "Resting gaze   ·   inferred pause"
        elif obj:
            name = ("Recalled   ·   " if memory.recalled else "")+obj.name
            if reading and reading[0]==obj.key:
                name = reading[2].label+"   ·   "+name
        self.brief.render(a,connected,self.thread,self.alert,name,self.show_targets)
        self.update_viewport_status(connected)

    def update_viewport_status(self,connected):
        prompt = ""
        if self.alert:
            caption = self.brief.caption.text().split("   ·",1)[0]
            question = "Reply in Codex" if self.deck.privacy.enabled else self.alert[1].status.request.question
            prompt = caption+"   ·   "+question
        self.viewport_status.emit(self.link.text(),connected,prompt)

    def show_activity(self):
        self.activity_window.show()
        self.activity_window.raise_()
