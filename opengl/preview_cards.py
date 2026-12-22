"""Expandable live activity targets for the portrait viewport."""
import base64
import sys
import os
from collections import OrderedDict
from time import monotonic
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from PySide6.QtCore import QBuffer, QEvent, QIODevice, QObject, QProcess, Qt, QTimer, QSize
from PySide6.QtGui import QColor, QFontDatabase, QImageReader, QLinearGradient, QPainter, QPen, QPixmap, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import (QGraphicsOpacityEffect, QDialog, QFrame, QHBoxLayout, QLabel,
                               QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout)

from attention import terms, topics
from code_reading import LineReader, Stop, unproject
from review_monitor import MonitorSurface, review_locations
from PySide6.QtCore import QPointF, QRectF
from viewport_privacy import ViewportPrivacy
from video_review import VideoClip, VideoPlayback, project_video
from activity_details import Detail, clean
from reactions import verdict
from preview_data import ROOT, Change, Edits, SavedFiles, change

# Preview formats supply only styling, never the number or placement of objects.
COLORS = dict(Web="#7bcaff", Files="#82e3c2", Review="#ecacdf", Code="#b2a1ff",
              Run="#ffbf78", Tests="#a9de7a", Task="#b4dff3", Moment="#fbc297")
TONES = dict(chat="#8bd5ff", note="#c8bcff", warm="#ffb8d5", idea="#ffc677",
             caution="#ff9f91", good="#98edc1")


def reviewed_image(url):
    """Only decode raster media returned by a matched image review."""
    data = QBuffer()
    try:
        data.setData(base64.b64decode(url.split(",", 1)[1], validate=True))
    except (ValueError, IndexError):
        return QPixmap()
    data.open(QIODevice.ReadOnly)
    reader = QImageReader(data)
    size = reader.size()
    if bytes(reader.format()) not in (b"png", b"jpeg", b"webp", b"bmp") or not size.isValid() or size.width()*size.height() > 32000000:
        return QPixmap()
    if max(size.width(),size.height()) > 2048:
        reader.setScaledSize(size.scaled(QSize(2048,2048), Qt.KeepAspectRatio))
    return QPixmap.fromImage(reader.read())


class DiffColor(QSyntaxHighlighter):
    enabled = True

    def highlightBlock(self, text):
        style = {"+":(1,"#a9f6be"), "-":(2,"#ffb9b6"), "@":(3,"#a8cfff")}.get(text[:1])
        if self.enabled and style:
            state,ink = style
            self.setCurrentBlockState(state)
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(ink))
            self.setFormat(0,len(text),fmt)
        else:
            self.setCurrentBlockState(0)


class DiffEditor(QPlainTextEdit):
    """Tint visible diff rows across the viewport, including wrapped continuations."""
    colors_by_state = {1:("#1fbc63","#7de19a"),2:("#e45260","#ef9395"),3:("#5288cf","#89b2ea")}

    def paintEvent(self,event):
        super().paintEvent(event)
        painter = QPainter(self.viewport())
        block = self.firstVisibleBlock()
        while block.isValid():
            bounds = self.blockBoundingGeometry(block).translated(self.contentOffset())
            if bounds.top()>event.rect().bottom():
                break
            colors = self.colors_by_state.get(block.userState())
            if colors and bounds.bottom()>=event.rect().top():
                band = QRectF(0,bounds.top(),self.viewport().width(),bounds.height())
                tint = QColor(colors[0])
                tint.setAlpha(44)
                painter.fillRect(band,tint)
                band.setWidth(2)
                painter.fillRect(band,QColor(colors[1]))
            block = block.next()
        painter.end()


def editor(size, diff=True, background="transparent"):
    area = DiffEditor() if diff else QPlainTextEdit()
    area.setReadOnly(True)
    area.setLineWrapMode(QPlainTextEdit.NoWrap)
    font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
    font.setPixelSize(size)
    area.setFont(font)
    area.setStyleSheet(f"background:{background}; color:#d5e0eb; border:none")
    if diff:
        area.colors = DiffColor(area.document())
    area.setMinimumSize(0, 0)
    return area


def show_change(area, item):
    area.setPlainText(item.body)
    cursor = area.textCursor()
    cursor.setPosition(area.document().findBlockByNumber(item.focus).position())
    area.setTextCursor(cursor)
    area.centerCursor()
    area.horizontalScrollBar().setValue(0)


class Card(QFrame):
    def __init__(self, view, key):
        super().__init__(view)
        self.key = key
        self.console = key in ("Run","Tests")
        self.code_related = key in ("Code", "Files", "Run", "Tests")
        self.setObjectName("preview")
        self.setAccessibleName(key + " preview")
        self.setAttribute(Qt.WA_TranslucentBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 7)
        layout.setSpacing(4)
        header = QHBoxLayout()
        self.title = QLabel(key)
        self.title.setTextFormat(Qt.PlainText)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.title.setStyleSheet("font-size:11px; font-weight:600; color:"+COLORS[key])
        header.addWidget(self.title, 1)
        self.pin = QPushButton("◇")
        self.pin.setAccessibleName("Pin target")
        self.pin.setCheckable(True)
        self.pin.setFixedSize(24,22)
        self.pin.setToolTip("Keep this object visible")
        self.pin.toggled.connect(lambda on: self.pin.setText("◆" if on else "◇"))
        header.addWidget(self.pin)
        self.transport = None
        if key == "Review":
            self.transport = QPushButton("Replay")
            self.transport.setAccessibleName("Video playback")
            self.transport.setMinimumWidth(48)
            self.transport.hide()
            header.addWidget(self.transport)
        self.expand = QPushButton("↗")
        self.expand.setToolTip("Enlarge " + key.lower() + " preview")
        self.expand.setAccessibleName(self.expand.toolTip())
        self.expand.setFixedSize(26, 22)
        self.expand.clicked.connect(self.enlarge)
        header.addWidget(self.expand)
        layout.addLayout(header)
        self.dialog = QDialog(self)
        self.dialog.setStyleSheet("QDialog { background:#1b2633; color:#e4edf7; } QLabel { color:#e4edf7; }")
        self.dialog.resize(980, 710)
        detail = QVBoxLayout(self.dialog)
        self.subject = QLabel()
        self.subject.setTextFormat(Qt.PlainText)
        self.subject.setStyleSheet("font-weight:500; color:#e4edf7; font-size:11px")
        self.subject.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        if self.console:
            prompt_row = QHBoxLayout()
            self.prompt = QLabel("❯")
            self.prompt.setStyleSheet("color:#89d6ad; font-size:11px")
            prompt_row.addWidget(self.prompt)
            prompt_row.addWidget(self.subject,1)
            layout.addLayout(prompt_row)
        else:
            layout.addWidget(self.subject)
        self.opacity = QGraphicsOpacityEffect(self)
        self.opacity.setOpacity(0.)
        self.setGraphicsEffect(self.opacity)
        self.private_display = False
        self.version = -1
        self.rect_now = None
        self.alpha = 0.
        self.hovered = False
        self.reader_open = False
        self.dialog.installEventFilter(self)
        if key in ("Web", "Review"):
            self.page = QLabel()
            self.page.setAlignment(Qt.AlignCenter)
            self.page.setTextFormat(Qt.PlainText)
            self.page.setWordWrap(True)
            self.page.setStyleSheet("color:#d9e7f2; font-size:11px")
            self.page.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
            self.full = QLabel()
            self.full.setStyleSheet("font-size:12px")
            self.full.setTextFormat(Qt.PlainText)
            self.full.setAlignment(Qt.AlignCenter)
            self.full.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
            self.full.installEventFilter(self)
            self.image = QPixmap()
            layout.addWidget(self.page, 1)
        else:
            background = "#101922" if self.code_related else "transparent"
            if self.console:
                background = "#0b1115"
            self.diff = editor(11, key == "Code", background)
            self.diff.setLineWrapMode(QPlainTextEdit.WidgetWidth)
            self.full = editor(12, key == "Code", background)
            if self.console:
                self.console_heading = QLabel()
                self.console_heading.setTextFormat(Qt.PlainText)
                detail.addWidget(self.console_heading)
                self.dialog.setStyleSheet("QDialog { background:#0b1115; } QLabel { color:#9ce3be; }")
                for label in (self.subject,self.console_heading,self.title):
                    label.setFont(self.diff.font())
                self.subject.setStyleSheet("color:#9ce3be; font-size:11px")
                for area in (self.diff,self.full):
                    area.setLineWrapMode(QPlainTextEdit.NoWrap)
                    area.setStyleSheet("background:#0b1115; color:#d5e5dd; border:none; selection-background-color:#294b42")

            layout.addWidget(self.diff, 1)
        detail.addWidget(self.full)
        self.reader = None
        if key=="Code":
            self.reader = LineReader(self)
            header.insertWidget(1,self.reader.follow)
            header.insertWidget(2,self.reader.restart)
            detail.insertWidget(0,self.reader.resume)
            detail.insertWidget(0,self.reader.navigation)
        self.setStyleSheet("""
            QPushButton { font-size:11px; color:#f1f5fa; background:#273847; border:0; border-radius:6px; }
            QPushButton:hover { background:#49627a; }
            QComboBox { background:#1b2939; color:#e7eff9; font-size:10px; padding:2px; }
        """)
        self.active = None
        self.accent = COLORS[key]
        self.set_active(False)
        self.hide()

    def set_active(self, active):
        if self.active == active and getattr(self,"painted_accent",None) == self.accent:
            return
        self.active = active
        self.painted_accent = self.accent
        self.title.setStyleSheet("font-size:11px; font-weight:600; color:"+self.accent)
        self.rim = QColor(self.accent) if active else QColor(201,222,235)
        self.rim.setAlpha(110 if active else 80)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        bounds = QRectF(self.rect())
        if self.code_related:
            edge = self.accent if self.active else "#45576b"
            painter.setPen(QPen(QColor(edge),1.))
            painter.setBrush(QColor("#0b1115" if self.console else "#101922"))
            painter.drawRoundedRect(bounds.adjusted(.5,.5,-.5,-.5),12,12)
            if self.console:
                y = self.title.geometry().bottom()+3
                painter.setPen(QPen(QColor("#324448"),1.))
                painter.drawLine(8,y,self.width()-8,y)
            painter.end()
            return
        # Keep the portrait visible through the rim even when the reader is opaque.
        painter.setPen(QPen(self.rim,2.))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(bounds.adjusted(1,1,-1,-1),11,11)
        body = bounds.adjusted(2,2,-2,-2)
        glass = QLinearGradient(body.topLeft(),body.bottomLeft())
        glass.setColorAt(0,QColor("#465768"))
        glass.setColorAt(1,QColor("#1b2633"))
        painter.setPen(Qt.NoPen)
        painter.setBrush(glass)
        painter.drawRoundedRect(body,10,10)
        painter.end()

    def update_density(self):
        # Composite the whole card so images, editor ink and glass fade together.
        resting = self.alpha if self.code_related else .72*self.alpha
        self.opacity.setOpacity(1. if self.hovered or self.reader_open else resting)

    def set_hovered(self, hovered):
        self.hovered = hovered
        self.update_density()

    def video_frame(self, clip):
        self.image = clip.poster if clip.poster is not None else QPixmap()
        self.expand.setEnabled(not self.image.isNull())
        if self.image.isNull() or clip.status == "Video unavailable":
            self.page.setText(clip.status)
            self.full.setText(clip.status)
        else:
            self.update_image()

    def update_image(self):
        if self.key in ("Web","Review") and not self.image.isNull():
            for label in (self.page, self.full):
                if (label is self.page or self.dialog.isVisible()) and label.width() > 0 and label.height() > 0:
                    label.setPixmap(self.image.scaled(label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def eventFilter(self, obj, event):
        if obj is self.dialog and event.type() in (QEvent.Show,QEvent.Hide):
            self.reader_open = event.type() == QEvent.Show
            self.update_density()
        elif obj is getattr(self,"full",None) and event.type() == QEvent.Resize:
            self.update_image()
        return False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_image()

    def set_page(self, url, message, image=None):
        host = urlsplit(url).hostname
        self.title.setText("Web  ·  " + (host or ("Search" if "Searching" in message else "Browsing")))
        self.title.setToolTip(url)
        self.dialog.setWindowTitle(url or "Web")
        self.image = image if image is not None else QPixmap()
        self.expand.setEnabled(not self.image.isNull())
        self.page.setText(message)
        self.full.setText(message)
        self.update_image()

    def display(self, obj, privacy=None):
        private = bool(privacy and privacy.enabled)
        if self.version == obj.version and self.private_display == private:
            return
        self.version = obj.version
        result = verdict(self.key,obj.data) if isinstance(obj.data,Detail) else None
        self.private_display = private
        if private:
            obj = privacy.present(obj,result)
        self.scan_locations = None
        self.display_name = Path(obj.name).name
        self.subject.setText(Path(obj.name).name if obj.kind in ("Files","Code","Review") else obj.name)
        self.subject.setToolTip(obj.name)
        self.subject.setVisible(obj.kind!="Web")
        self.pin.blockSignals(True)
        self.pin.setChecked(obj.pinned)
        self.pin.setText("◆" if obj.pinned else "◇")
        self.pin.blockSignals(False)
        if obj.kind == "Web":
            self.set_page(*obj.data)
            if private:
                self.title.setText(obj.name)
            path = urlsplit(obj.data[0]).path
            self.subject.setText(path)
            self.subject.setVisible(bool(path and path != "/"))
            return
        if obj.kind == "Review":
            video = isinstance(obj.data, VideoClip)
            self.transport.setVisible(video)
            if video:
                self.title.setText("Video review")
                self.dialog.setWindowTitle(obj.name)
                self.video_frame(obj.data)
                return
            self.title.setText("Image review")
            self.image = obj.data if isinstance(obj.data,QPixmap) else QPixmap()
            self.expand.setEnabled(not self.image.isNull())
            self.page.setText(obj.data if isinstance(obj.data,str) else "")
            self.full.setText(self.page.text())
            self.dialog.setWindowTitle(obj.name)
            self.update_image()
        elif obj.kind == "Moment":
            self.title.setText("Activity")
            self.subject.setText(obj.name)
            self.diff.setPlainText(obj.name)
            self.full.setPlainText(obj.name)
            self.dialog.setWindowTitle(obj.name)
        elif isinstance(obj.data, Change):
            self.title.setText(("Edit" if obj.kind=="Code" else "Read")+"  ·  "+obj.data.summary)
            self.dialog.setWindowTitle(obj.name+"   ·   "+obj.data.summary)
            if self.reader:
                self.reader.load(obj)
            else:
                show_change(self.diff,obj.data)
                show_change(self.full,obj.data)
        elif isinstance(obj.data, Detail):
            self.terminal(obj.data,result)
        else:
            self.title.setText("Activity")
            self.dialog.setWindowTitle(obj.name)
            self.diff.setPlainText(str(obj.data))
            self.full.setPlainText(str(obj.data))

    def terminal(self, item, result):
        tone = "good" if result == "success" else "caution"
        self.accent = TONES[tone] if result else COLORS[self.key]
        if self.console:
            name = "Test terminal" if self.key == "Tests" else "Terminal"
            self.title.setText(f"›_  {item.status}  ·  {name}")
            self.console_heading.setText(f"›_  {name}   ·   {item.status}    {item.label}")
        else:
            self.title.setText(f"{self.key}  ·  {item.status}")
        self.title.setToolTip(item.label)
        self.dialog.setWindowTitle(f"{self.key} · {item.label} · {item.status}")
        text = item.text or ("Waiting for output…" if item.status == "Running" else "No output")
        for area in (self.diff, self.full):
            bar = area.verticalScrollBar()
            position = bar.value()
            follow = position == bar.maximum() or getattr(self, "job", None) != item.id
            column = area.horizontalScrollBar().value()
            area.setPlainText(text)
            area.horizontalScrollBar().setValue(column)
            bar.setValue(bar.maximum() if follow else position)
        self.job = item.id

    def enlarge(self):
        self.dialog.show()
        self.dialog.raise_()
        self.update_image()


class PreviewDeck(QObject):
    """Project world objects, keeping only the visible subset in Qt widgets."""
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.privacy = ViewportPrivacy()
        self.monitor = MonitorSurface(view) if view is not None else None
        if self.monitor is not None:
            self.monitor.selected.connect(self.recall)
        self.cards = {}
        self.points = {}
        self.labels = {}
        self.source = None
        self.project = ROOT
        self.width_percent = 32
        self.submitted = OrderedDict()
        self.request = None
        self.latest_key = None
        self.processes = {}
        self.enabled = False
        self.memory = None
        self.history = None
        self.jobs = {}
        self.playback = None
        self.video_key = None
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.layout)
        self.last = monotonic()

    def read_files(self, item):
        source = self.source
        entries = []
        for name in item.paths if source else ():
            text = source.read(name)
            if text is None:
                continue
            lines = text.splitlines()
            first, last = item.focus or (1,len(lines))
            if first < 0:
                first, last = max(1,len(lines)+first+1),len(lines)
            last = min(len(lines), last)
            body = "\n".join(f"{n:4}  {line}" for n, line in enumerate(lines[first-1:last], first))
            label = f"L{first}–{last}"
            if len(body) > 32000:
                body = body[:32000].rsplit("\n", 1)[0] + "\n…"
                label += " · excerpt"
            entries.append(Change(name, clean(body), label, 0))
        if not entries:
            # A different project's relative paths must never resolve inside GNM.
            name = item.paths[0] if item.paths else item.label
            summary = item.status if len(item.paths)<2 else f"{len(item.paths)} files"
            body = item.text or ("Waiting for file output…" if item.status=="Reading" else "No file output returned")
            if len(item.paths)>1:
                body = "  ·  ".join(item.paths)+"\n\n"+body
            return [Change(name,body,summary,0)]
        return entries

    def open_video(self, filename):
        if not self.enabled or self.privacy.enabled or self.memory is None:
            return
        path = project_video(self.project, filename)
        if path is None:
            return
        key = "video:" + path.relative_to(self.project).as_posix()
        self.stop_video()
        clip = VideoClip(path)
        self.memory.store(key, "Review", path.name, clip, self.view.elapsed)
        self.video_key = self.latest_key = key
        try:
            self.playback = VideoPlayback(self)
        except ImportError:
            clip.status = "Qt Multimedia is unavailable"
            self.video_key = None
            return
        self.playback.frame.connect(self.video_frame)
        self.playback.changed.connect(self.video_state)
        self.playback.start(clip)
        self.memory.secondary = None
        self.layout()

    def stop_video(self):
        self.video_key = None
        player, self.playback = self.playback, None
        if player:
            player.close_clip()
            player.deleteLater()

    def video_playing(self):
        return self.playback is not None and self.playback.playing()

    def video_frame(self):
        card = self.cards.get(self.video_key)
        if card and not self.privacy.enabled and self.playback.clip:
            card.video_frame(self.playback.clip)

    def video_state(self):
        card = self.cards.get(self.video_key)
        if card and self.playback and self.playback.clip:
            card.video_frame(self.playback.clip)
            self.video_button(card)

    def video_button(self, card):
        if self.video_playing():
            card.transport.setText("Pause")
        elif self.playback and self.playback.player.position() and self.playback.clip.status != "Finished":
            card.transport.setText("Resume")
        else:
            card.transport.setText("Replay")

    def toggle_video(self, key):
        obj = self.memory.items.get(key) if self.memory else None
        if not obj or not isinstance(obj.data, VideoClip) or self.privacy.enabled:
            return
        if key != self.video_key or obj.data.status == "Video unavailable":
            self.open_video(str(obj.data.path))
        else:
            self.memory.attend(key,self.view.elapsed)
            self.playback.toggle()

    def drop(self, key):
        card = self.cards.pop(key)
        card.dialog.hide()
        card.dialog.deleteLater()
        card.hide()
        card.deleteLater()

    def clear(self):
        self.stop_video()
        self.latest_key = None
        self.submitted.clear()
        if self.request:
            activity = self.request[0]
            activity.previews.clear()
            activity.history.clear()
            activity.references = frozenset()
        for proc in self.processes.values():
            proc.kill()
        self.processes.clear()
        for key in list(self.cards):
            self.drop(key)
        self.jobs.clear()
        self.labels.clear()
        self.points.clear()
        if self.monitor is not None:
            self.monitor.hide()
            self.monitor.reticle = None
        if self.memory:
            self.memory.items.clear()
            self.memory.context = frozenset()
            self.memory.release(self.view.elapsed)
        if self.source:
            self.source.watching.clear()
            self.source.stats.clear()

    def enable(self, enabled):
        if enabled == self.enabled:
            return
        self.enabled = enabled
        self.clear()
        self.request = None
        self.memory = self.view.performance.attention if enabled else None
        if self.source:
            self.source.close()
        self.source = None
        if enabled and self.project:
            self.source = SavedFiles() if self.project==ROOT else SavedFiles(self.project,background=True)
        if enabled:
            self.timer.start()
        else:
            self.timer.stop()

    def visit(self, obj, url):
        # Web renders belong to specific pages, including when several arrive
        # while the previous page is still loading. Never fetch on recall.
        if obj.key in self.processes:
            return
        if len(self.processes)>=3:
            oldest = next(iter(self.processes))
            self.processes.pop(oldest).kill()
        proc = QProcess(self)
        self.processes[obj.key] = proc
        def finish(*_):
            if self.processes.get(obj.key) is proc:
                del self.processes[obj.key]
                if self.memory.items.get(obj.key) is obj:
                    image = QPixmap()
                    if image.loadFromData(proc.readAllStandardOutput(),"PNG"):
                        obj.data = (url, "", image)
                    else:
                        obj.data = (url,"Page preview unavailable.",None)
                    obj.version += 1
            proc.deleteLater()
        proc.finished.connect(finish)
        proc.errorOccurred.connect(lambda error: finish() if error==QProcess.FailedToStart else None)
        timer = QTimer(proc)
        timer.setSingleShot(True)
        timer.timeout.connect(proc.kill)
        timer.start(15500)
        interpreter = sys.executable if os.name=="nt" or "GNM_BROWSER_CHANNEL" in os.environ else "/usr/bin/python3"
        proc.start(interpreter,[str(Path(__file__).with_name("page_snapshot.py"))])
        proc.write((url+"\n").encode())
        proc.closeWriteChannel()

    def submitted_edit(self, name, kind, body):
        # Never pass this text to a shell. Only compare complete submitted
        # versions of the same path. A saved diff takes priority on the next poll.
        prior = self.submitted.pop(name,None)
        if kind=="Write":
            self.submitted[name] = body
            if prior is not None and prior!=body:
                diff = change(name,prior,body)
                diff.summary = "Submitted diff"
                return diff
        elif kind=="Append":
            if prior is not None and len(prior)+len(body)<=256*1024:
                self.submitted[name] = prior+body
            body = "\n".join("+"+s for s in body.splitlines())
        while len(self.submitted)>32:
            self.submitted.popitem(last=False)
        focus = next((i for i,s in enumerate(body.splitlines()) if s.startswith(("+","-"))),0)
        return Change(name,body,"Saved diff" if kind=="Saved diff" else "Submitted "+kind.lower(),focus)

    def record(self, action, item, serial, historic=False):
        memory = self.memory
        now = self.view.elapsed
        if action in ("Files","Run","Tests","Review") and not isinstance(item,Detail):
            return
        if isinstance(item,Detail) and item.status=="Hidden":
            return
        if isinstance(item,Detail) and item.images and action!="Review":
            # A single tool can produce text and several images. Keep both.
            images = Detail(item.id,"Image",images=item.images,paths=item.image_paths,status="Reviewed")
            item.images = ()
            if item.text:
                self.record(action,item,serial,historic)
            else:
                memory.items.pop("job:"+item.id,None)
                memory.items.pop("lookup:"+item.id,None)
            self.record("Review",images,serial,historic)
            return
        def put(key, name, data, resolved=False):
            self.latest_key = key
            return memory.store(key,action,name,data,now,historic=historic,resolved=resolved)
        if action == "Web":
            if not item or item=="search":
                put(f"search:{serial}", "Web search", ("","Search · No open page",None))
            else:
                name = (urlsplit(item).hostname or "Page") + urlsplit(item).path
                obj = put("url:"+item, name, (item,"Earlier visit" if historic else "Loading page…",None))
                if not historic:
                    self.visit(obj,item)
        elif action == "Code":
            names = item.paths if isinstance(item,Edits) else item
            if self.source and not historic:
                self.source.watch(names)
            submitted = set()
            if isinstance(item,Edits):
                for name,kind,body in item.excerpts:
                    preview = self.submitted_edit(name,kind,body)
                    preview.body = clean(preview.body)
                    put("file:"+name,name,preview)
                    submitted.add(name)
            if self.source and historic:
                for name in names:
                    if name in submitted:
                        continue
                    text = self.source.read(name)
                    if text is not None:
                        memory.store("file:"+name,"Files",name,Change(name,clean(text[:24000]),"Current copy",0),now,historic=True)
        elif action=="Files" and isinstance(item,Detail):
            for entry in reversed(self.read_files(item)):
                single = self.source is not None or len(item.paths)==1
                key = "file:"+entry.name if single and entry.name in item.paths else "lookup:"+item.id
                put(key,entry.name,entry)
        elif action=="Review" and isinstance(item,Detail):
            if not item.images:
                if not historic:
                    put("image:"+(item.paths[0] if item.paths else item.id),item.label,item.status)
                return
            for i, data in enumerate(item.images):
                path = item.paths[i] if i<len(item.paths) else ""
                image = reviewed_image(data)
                key = path or item.id+(":"+str(i) if i else "")
                put("image:"+key,path or "Image "+str(i+1),image if not image.isNull() else "Unsupported image")
            item.images = ()
        elif isinstance(item,Detail):
            key = "job:"+item.id
            if item.mirrored and action in self.jobs:
                key = self.jobs[action]
            elif not item.mirrored:
                self.jobs[action] = key
            title = item.label
            if item.mirrored and key in memory.items:
                title = memory.items[key].name
            result = verdict(action,item)
            current = memory.items.get(memory.primary)
            if (not historic and item.edit_output and current and current.kind=="Code"
                    and current.strength(now)>.2 and result in (None,"success")):
                # Surface the command log without interrupting the edit being read.
                log = memory.store(key,action,title,item,now,historic=True,resolved=result=="success")
                log.touched = now
                log.span = memory.seconds*.48
                log.release = now+log.span
            else:
                put(key,title,item,result=="success")
        elif action=="Task" and item:
            put("task:"+str(serial), str(item), "Working on "+str(item))

    def refresh(self, activity):
        if not self.enabled:
            return
        now = self.view.elapsed
        memory = self.memory
        memory.aspect = np.clip(self.view.width()/max(1,self.view.height()),.94,1.65)
        request = (activity,activity.request)
        cold = self.request is None or self.request[0] is not activity
        if request != self.request:
            if cold:
                self.clear()
            else:
                memory.release(now)
            if self.source:
                self.source.watching.clear()
                self.source.stats.clear()
            self.jobs.clear()
            self.serial = -1
            self.last_cue = None
            self.last_update = None
            self.request = request

        cue = activity.reactions.current
        same_cue = self.last_cue and self.last_cue[1] == cue
        changed = self.last_cue != (activity.state,cue)
        self.last_cue = (activity.state,cue)
        lookup = activity.references
        activity.references = frozenset()
        memory.context = topics(activity.progress)
        if activity.state=="Update" and self.last_update != activity.progress:
            self.last_update = activity.progress
            if not cold and not lookup and cue.target=="Update":
                lookup = terms(activity.progress)
        current_start = activity.previews[0][0] if activity.previews else activity.revision+1
        events = (*activity.history,*activity.previews) if cold else tuple(activity.previews)
        activity.history.clear()
        activity.previews.clear()
        seen = set()
        fresh = False
        for serial, action, hint in events:
            if serial<=self.serial:
                continue
            self.serial = serial
            if isinstance(hint,Detail):
                if id(hint) in seen:
                    continue
                seen.add(id(hint))
            self.latest_key = None
            self.record(action,hint,serial,historic=cold)
            if serial < current_start:
                self.latest_key = None
            fresh = True
        if cold:
            self.serial = activity.revision
            memory.revision += 1
            return
        for item in self.source.poll() if self.source else ():
            item.body = clean(item.body)
            memory.store("file:"+item.name,"Code",item.name,item,now)
            fresh = True
        if lookup and not fresh and memory.match(lookup,now):
            return
        if changed:
            if activity.state in ("Done","Stopped","Reply"):
                memory.release(now,complete=True)
                if same_cue:
                    return
            if activity.state=="Update" and cue.target=="Update" and memory.comparing and now-memory.since<9:
                return
            if cue.target and not (fresh and activity.state in ("Run","Tests","Code","Review","Files","Web")):
                obj = memory.store("moment:"+str(activity.revision),"Moment",cue.target,cue,now)
                obj.span = 3.8
                obj.release = now+obj.span
            elif cue.target and fresh and memory.primary:
                # A result gets a separate, short look after the evidence.
                obj = memory.store("moment:"+str(activity.revision),"Moment",cue.target,cue,now,historic=True)
                memory.badge = obj.key
                obj.touched, obj.span, obj.release = now, 4.2, now+4.2
                memory.since = now

    def recall(self, key):
        if self.memory and key in self.memory.items:
            self.memory.attend(key,self.view.elapsed,recall=True)
            self.layout()

    def pin(self, key, on):
        if self.memory and key in self.memory.items:
            obj = self.memory.items[key]
            obj.pinned = on
            self.memory.attend(key,self.view.elapsed,recall=True)

    def resume_reading(self, key, on):
        memory = self.memory
        if on and memory and key in memory.items and key in self.cards:
            memory.attend(key,self.view.elapsed,recall=True)
            # Resume the same spot even after the idle gaze returned to the viewer.
            self.cards[key].reader.visits = memory.items[key].visits

    def layout(self):
        view = self.view
        if not self.enabled or not hasattr(view,"mvp") or getattr(view.performance,"attention",None) is not self.memory:
            return
        memory = self.memory
        now = view.elapsed
        clock = monotonic()
        dt = min(.12,clock-self.last)
        self.last = clock
        w,h = view.width(), view.height()
        video = memory.items.get(self.video_key)
        if video and self.video_playing():
            if memory.primary != video.key:
                memory.attend(video.key, now)
            memory.secondary = memory.badge = None
            video.touched = now
            video.release = now + video.span
        memory._trim(now)
        memory.reading = None
        looking = memory.fixation(now)
        self.monitor.configure(view,self.history)
        capacity = max(1,min(4,int(self.monitor.sheet.width()/150)))
        selected = memory.visible(now,min(8,1+2*capacity))
        primary = memory.items.get(memory.primary)
        focus = primary
        selected_keys = {obj.key for obj in selected}
        if focus is None or focus.key not in selected_keys or focus.kind=="Moment":
            focus = None
        eye_edges = []
        perf = view.performance
        for offset in (-.047,.047):
            clip = view.mvp @ np.r_[perf.eye_center+perf.frame[:,0]*offset,1.]
            if clip[3]>.02:
                sx,sy = (clip[:2]/clip[3]*[1,-1]+1)*[w/2,h/2]
                eye_edges.append(self.monitor.plane.mapFromScene(QPointF(sx,sy)).x())
        eye_bounds = (min(eye_edges),max(eye_edges)) if eye_edges else None
        slots = self.monitor.slots(selected,focus,self.width_percent,eye_bounds)
        self.points.clear()
        self.labels.clear()
        self.monitor.reticle = None
        wanted = set(slots)
        anchor = perf.eye_center + perf.frame[:,2]*.246
        for obj in selected:
            level = obj.strength(now)
            if obj.kind=="Moment":
                self.labels[obj.key] = (obj,level)
            if obj.key in self.cards and self.cards[obj.key].key != obj.kind:
                self.drop(obj.key)
            if obj.key not in self.cards:
                card = self.cards[obj.key] = Card(None,obj.kind)
                self.monitor.attach(card,obj.key)
                card.pin.toggled.connect(lambda on,key=obj.key:self.pin(key,on))
                if card.transport is not None:
                    card.transport.clicked.connect(lambda _,key=obj.key:self.toggle_video(key))
                if card.reader:
                    card.reader.follow.toggled.connect(lambda on,key=obj.key:self.resume_reading(key,on))
                    card.reader.focus_requested.connect(lambda key=obj.key:self.resume_reading(key,True))
                card.show()
            card = self.cards[obj.key]
            proxy = card.graphicsProxyWidget()
            card.display(obj,self.privacy)
            if isinstance(obj.data, VideoClip) and not self.privacy.enabled:
                if obj.key == self.video_key:
                    self.video_button(card)
                else:
                    card.transport.setText("Replay")
            card.set_active(view.performance.look==obj.key)
            prominent = obj is focus
            slot = slots[obj.key]
            condensed = not prominent and (slot.height()<58 or slot.width()<112)
            card.pin.setVisible(not condensed)
            card.expand.setVisible(not condensed)
            body = card.page if obj.kind in ("Review","Web") else card.diff
            body.setVisible(not condensed)
            show_subject = prominent or (card.console and slot.height()>=76 and not condensed)
            card.subject.setVisible(show_subject and bool(card.subject.text()))
            if card.console:
                card.prompt.setVisible(show_subject and bool(card.subject.text()))
            if card.reader:
                card.reader.follow.setVisible(prominent)
                card.reader.restart.setVisible(prominent)
            if prominent and obj.kind in ("Web","Review") and not card.image.isNull():
                center = slot.center()
                ideal = slot.width()*card.image.height()/card.image.width()+58
                slot.setHeight(min(slot.height(),max(slot.height()*.64,ideal)))
                slot.moveCenter(center)
            target = np.array(slot.getRect())
            card.rect_now = target if card.rect_now is None else card.rect_now+(target-card.rect_now)*(1.-np.exp(-15*dt))
            proxy.setZValue(2 if prominent else 1)
            proxy.setGeometry(QRectF(*card.rect_now))
            self.fade(card,level*.70 if card.code_related and not prominent else level,dt)
            # Map the displayed content, including letterboxing, scroll and animation.
            local = proxy.boundingRect().center()
            step = None
            if card.reader:
                step = card.reader.tick(obj,looking is obj,now)
                card.subject.setText(f"{step.label}   ·   {card.display_name}" if step else card.display_name)
            elif obj.kind in ("Web","Review"):
                local = QPointF(card.page.geometry().center())
                if looking is obj:
                    tick = int(max(0,now-memory.since)/1.08)
                    if card.scan_locations is None or (obj.key == self.video_key and
                                                        tick != getattr(card,"scan_tick",-1)):
                        card.scan_tick = tick
                        card.scan_locations = review_locations(card)
                    i = tick % len(card.scan_locations)
                    u,v = card.scan_locations[i]
                    if not card.image.isNull():
                        # Use the same fit as QLabel's centered preview.
                        size = card.image.size().scaled(card.page.size(),Qt.KeepAspectRatio)
                        local += QPointF((u-.5)*size.width(),(v-.5)*size.height())
                    step = Stop(i,0,0,"Review")
            target_pixel = proxy.mapToScene(local)
            if card.reader and step is not None:
                target_pixel = QPointF(*card.reader.pixel)
            pixel = np.array([target_pixel.x(),target_pixel.y()])
            world = unproject(view.mvp,anchor,pixel,w,h)
            obj.monitor_point = world
            self.points[obj.key] = pixel
            if world is not None and step is not None:
                memory.reading = (obj.key,obj.version,step,world)
            if world is not None and looking is obj and view.performance.look==obj.key:
                self.monitor.reticle = target_pixel
                self.monitor.reticle_bounds = proxy.mapRectToScene(proxy.boundingRect())
        for key in list(self.cards):
            if key not in wanted:
                card = self.cards[key]
                if card.dialog.isVisible() and key in memory.items:
                    card.hide()
                    continue
                self.fade(card,0.,dt)
                if card.alpha < .02:
                    self.drop(key)
            elif self.cards[key].isHidden():
                self.cards[key].show()
        self.monitor.route_input(self.cards.values())
        self.monitor.viewport().update()

    @staticmethod
    def fade(card, level, dt):
        card.alpha += (level-card.alpha)*(1.-np.exp(-12*dt))
        if abs(card.alpha-level)<.005:
            card.alpha = level
        card.update_density()
        card.setAttribute(Qt.WA_TransparentForMouseEvents, bool(card.alpha<.24))
