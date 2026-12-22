"""A viewport history of public actions with privacy-aware labels."""
from dataclasses import dataclass
from html import escape
from math import ceil, cos, tau
from time import monotonic

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient, QRegion
from PySide6.QtWidgets import QFrame, QListWidget, QListWidgetItem, QToolTip, QWidget

from chat_activity import tool_activity


LABELS = {"Files":"Read files", "Code":"Edit code", "Run":"Run command", "Tests":"Run tests",
          "Review":"Review image", "Web":"Visit website", "Task":"Tool call"}
COLORS = ("#a3cbe3","#8ed6bd","#b7a4ec","#e6bb86","#86c9ee")


@dataclass(frozen=True)
class Action:
    key: str
    label: str
    phase: str
    recording_label: str = ""


def action_event(payload):
    kind = payload.get("type")
    key = payload.get("call_id") or payload.get("id")
    if kind == "web_search_call":
        return Action("", "Web search", "instant")
    if not isinstance(key,str) or not key:
        return None
    if kind in ("function_call_output","custom_tool_call_output"):
        return Action(key,"","end")
    if kind in ("function_call","custom_tool_call"):
        name = payload.get("name")
        args = payload.get("arguments") or payload.get("input") or ""
        if isinstance(name,str):
            if "request_user_input" in name:
                label = "Ask for input"
            elif "update_plan" in name:
                label = "Update plan"
            else:
                category = tool_activity(name,args[:1600] if isinstance(args,str) else "")
                label = LABELS.get(category,"Wait" if category is None else "Tool call")
            return Action(key,label,"start")
    return None


@dataclass(frozen=True)
class Row:
    label: str
    lane: int
    phase: str
    tracks: tuple
    card: int
    file_key: str = ""
    change: str = ""
    recording_label: str = ""


class ActionTrail:
    def __init__(self):
        self.rows = []
        self.pending = {}
        self.file_events = set()
        self.last_card = -1

    def append(self,event):
        tracks = tuple(sorted({lane for lane,_ in self.pending.values()}))
        if event.phase == "start":
            if event.key in self.pending:
                return
            lane = next(i for i in range(1,len(tracks)+2) if i not in tracks)
            self.pending[event.key] = lane,event.label
            label = event.label
        elif event.phase == "end":
            item = self.pending.pop(event.key,None)
            if item is None:
                return
            lane,label = item
            label += " · returned"
        else:
            lane,label = 0,event.label
        self.rows.append(Row(label,lane,event.phase,tracks,self.last_card,recording_label=event.recording_label))

    def file_change(self,operation,key,name,action):
        tag = (operation,key,action)
        if operation:
            if tag in self.file_events:
                return
            self.file_events.add(tag)
        elif self.rows and (self.rows[-1].file_key,self.rows[-1].change)==(key,action):
            return
        tracks = tuple(sorted({lane for lane,_ in self.pending.values()}))
        lane = self.pending.get(operation,(0,""))[0]
        self.rows.append(Row(name,lane,"file",tracks,self.last_card,key,action))

    def message(self,label,index):
        self.last_card = index
        self.append(Action("",label,"message"))


class ActionGraph(QWidget):
    picked = Signal(int)
    step = 25

    def __init__(self,parent,privacy):
        super().__init__(parent)
        self.setAccessibleName("Chat action graph")
        self.setToolTip("Scroll through actions. Click a node to open its chat context.")
        self.privacy = privacy
        self.trail = None
        self.offset = 0
        self.row_count = 0
        self.remainder = 0
        self.hot = []
        self.team = QListWidget(self)
        self.team.setAccessibleName("Current chat goal and subagents")
        self.team.setFrameShape(QFrame.NoFrame)
        self.team.setFocusPolicy(Qt.NoFocus)
        self.team.setSelectionMode(QListWidget.NoSelection)
        self.team.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.team.setTextElideMode(Qt.ElideRight)
        self.team.setStyleSheet("QListWidget{background:rgba(26,38,48,195);color:#e4edf5;"
                                "border:0;border-radius:6px;font-size:11px} QListWidget::item{padding:3px}")
        self.team.hide()
        self.team_lines = []
        self.beacon_timer = QTimer(self)
        self.beacon_timer.setTimerType(Qt.PreciseTimer)
        self.beacon_timer.setInterval(33)
        self.beacon_timer.timeout.connect(self.update_beacon)
        self.hide()

    def update_beacon(self):
        self.update(0,max(0,self.height()-self.step),self.width(),self.step)

    def sync_beacon(self):
        visible_rows = self.history_capacity()
        at_latest = self.offset==0 or self.row_count<=visible_rows
        active = self.isVisible() and self.row_count>0 and at_latest
        if active and not self.beacon_timer.isActive():
            self.beacon_timer.start()
        elif not active:
            self.beacon_timer.stop()

    def showEvent(self,event):
        super().showEvent(event)
        self.sync_beacon()

    def hideEvent(self,event):
        self.beacon_timer.stop()
        super().hideEvent(event)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.place_team()
        self.sync_beacon()

    def has_team(self):
        return bool(self.team_lines)

    def place_team(self):
        height = min(23*self.team.count()+2,self.height()//2)
        self.team.setGeometry(0,0,self.width(),height)

    def show_team(self, lines):
        if self.team_lines == lines:
            return
        self.team_lines = list(lines)
        self.team.clear()
        for label in lines:
            item = QListWidgetItem(label,self.team)
            item.setToolTip("<qt>"+escape(label)+"</qt>")
        self.place_team()
        self.team.setVisible(bool(lines))
        self.update()

    def history_capacity(self):
        top = self.team.height()+4 if self.has_team() else 0
        return max(1,(self.height()-top)//self.step)

    def display(self,trail):
        if self.trail is not trail:
            self.offset = 0
        count = len(trail.rows) if trail else 0
        if self.offset and self.trail is trail:
            self.offset += max(0,count-self.row_count)
        self.row_count = count
        self.trail = trail
        self.sync_beacon()
        self.update()

    def wheelEvent(self,event):
        self.remainder += event.pixelDelta().y()*4 or event.angleDelta().y()
        count = int(self.remainder/120)
        self.remainder -= count*120
        if self.trail:
            limit = max(0,len(self.trail.rows)-self.history_capacity())
            self.offset = min(limit,max(0,self.offset+count))
        self.sync_beacon()
        self.update()
        event.accept()

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            for rect,card,_ in self.hot:
                if rect.contains(event.position()) and card>=0:
                    self.picked.emit(card)
                    return
        super().mousePressEvent(event)

    def row_label(self,row):
        if self.privacy.enabled and row.recording_label:
            return row.recording_label
        if not row.file_key:
            return row.label
        name = self.privacy.alias("Files",row.file_key) if self.privacy.enabled else row.label
        return name+"  ·  "+row.change

    def event(self,event):
        if event.type()==QEvent.ToolTip:
            for rect,_,row in self.hot:
                if (row.file_key or row.recording_label) and rect.contains(event.pos()):
                    QToolTip.showText(event.globalPos(),"<qt>"+escape(self.row_label(row))+"</qt>",self)
                    return True
        return super().event(event)

    def paintEvent(self,event):
        rows = self.trail.rows if self.trail else ()
        count = self.history_capacity()
        end = max(min(len(rows),count),len(rows)-self.offset)
        start = max(0,end-count)
        self.hot = []
        region = QRegion(self.team.geometry()) if self.has_team() else QRegion()
        # Mask the graph in its own alpha layer so the portrait shows through.
        dpr = self.devicePixelRatioF()
        layer = QImage(ceil(self.width()*dpr),ceil(self.height()*dpr),QImage.Format_ARGB32_Premultiplied)
        layer.setDevicePixelRatio(dpr)
        layer.fill(Qt.transparent)
        p = QPainter(layer)
        p.setRenderHint(QPainter.Antialiasing)
        font = QFont(self.font())
        font.setPixelSize(11)
        p.setFont(font)
        visible = rows[start:end]
        lanes = max((max((row.lane,*row.tracks)) for row in visible),default=0)
        spacing = min(9.,self.width()*.4/max(1,lanes))
        for i,row in enumerate(visible):
            y = self.height()-(end-start-i-.5)*self.step
            x = 10+spacing*row.lane
            half = self.step*.5
            for lane in (0,*row.tracks):
                lx = 10+spacing*lane
                p.setPen(QPen(QColor(COLORS[lane%len(COLORS)]),1.2))
                p.drawLine(QPointF(lx,y-half),QPointF(lx,y if lane==row.lane and row.phase=="end" else y+half))
            p.setPen(QPen(QColor(COLORS[row.lane%len(COLORS)]),1.5))
            if row.phase in ("start","end"):
                sign = -1 if row.phase=="start" else 1
                branch = QPainterPath(QPointF(10,y+half*sign))
                branch.cubicTo(10,y,x,y+half*sign,x,y)
                p.drawPath(branch)
                if sign<0:
                    p.drawLine(QPointF(x,y),QPointF(x,y+half))
            color = {"Added":"#8ae2ae","Deleted":"#ff9b9b","Renamed":"#b9abfa",
                     "Modified":"#eaca92","Appended":"#8ae2ae","Written":"#eaca92"}.get(row.change)
            ink = QColor(color or COLORS[row.lane%len(COLORS)])
            center = QPointF(x,y)
            if start+i==len(rows)-1:
                self.paint_beacon(p,center,ink)
            else:
                p.setBrush(ink)
                p.drawEllipse(center,3.7,3.7)
            left = 22+round(spacing*max((row.lane,*row.tracks)))
            label = self.row_label(row)
            width = max(1,min(self.width()-left-2,p.fontMetrics().horizontalAdvance(label)+18))
            chip = QRectF(left,y-9.5,width,19)
            p.setBrush(QColor(31,45,59,208))
            p.setPen(QPen(QColor(157,186,202,105),.8))
            p.drawRoundedRect(chip,8,8)
            p.setPen(QColor(color or "#e4eef5"))
            p.drawText(chip.adjusted(8,0,-6,0),Qt.AlignVCenter,
                       p.fontMetrics().elidedText(label,Qt.ElideRight,max(1,width-14)))
            hit = chip.adjusted(-left, -3, 0, 3)
            region |= QRegion(hit.toAlignedRect())
            self.hot.append((hit,row.card,row))
        if visible:
            bottom = self.height()-.5/dpr
            top = max(0,self.height()-len(visible)*self.step)+.5/dpr
            span = bottom-top
            if span>0:
                feather = min(32.,span*.22)/span
                fade = QLinearGradient(0,top,0,bottom)
                fade.setColorAt(0,Qt.transparent)
                fade.setColorAt(feather,Qt.black)
                fade.setColorAt(1,Qt.black)
                p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
                p.fillRect(self.rect(),fade)
        p.end()
        target = QPainter(self)
        target.drawImage(QPointF(0,0),layer)
        target.end()
        if region!=self.mask():
            self.setMask(region)

    @staticmethod
    def paint_beacon(p,center,ink):
        # A continuous phase keeps rapid arrivals from restarting the pulse.
        pulse = .5-.5*cos(tau*(monotonic()%3.2)/3.2)
        radius = 8.+4.*pulse
        halo = QRadialGradient(center,radius)
        glow = ink.lighter(120)
        glow.setAlpha(round(120+95*pulse))
        halo.setColorAt(0,glow)
        glow.setAlpha(round(60+75*pulse))
        halo.setColorAt(.52,glow)
        glow.setAlpha(0)
        halo.setColorAt(1,glow)
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(center,radius,radius)
        p.setBrush(ink.lighter(round(108+32*pulse)))
        p.setPen(QPen(QColor(246,253,255,round(120+110*pulse)),1.1))
        core = 3.5+1.1*pulse
        p.drawEllipse(center,core,core)
