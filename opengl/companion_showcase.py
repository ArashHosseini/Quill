"""A scripted, isolated portrait shoot using the live companion rig and gaze cards."""
from queue import SimpleQueue
from threading import Thread
import sys

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from activity_details import Detail
from emotion_score import BEATS
from preview_data import Change
from reactions import Cue
from viewer import DEFAULT_LIGHT, HERE, LIGHTS, Window, create_app, gnm_numpy


PAGE = "https://google.github.io/GNM/index.html"
LIGHT_NAMES = tuple(LIGHTS)
KINDS = {"Web","Files","Code","Run","Tests","Review","Moment","Task"}
SHOTS = [
    ("Listening","Viewer","The brief","Turn from profile to camera. Hold the gaze for a beat."),
    ("Curiosity","Web","GNM","Explore the head model on the GNM project page."),
    ("Recognition","Files","head_follow.py","Find the rig’s delay between the eyes and the neck."),
    ("Intrigue","Review","Side","Study the shadow across the face in the opening shot."),
    ("Anticipation","Task","Shot list","Block the turn at 60 frames per second."),
    ("Composure","Code","turn.py","Build the first camera pass. Follow the highlighted lines."),
    ("Surprise","Tests","Timing","The head moved on frame one. The eyes were meant to lead."),
    ("Skepticism","Run","Inspect frames","Read the first few samples of the take."),
    ("Confusion","Files","head_follow.py","The rig specifies a delay. Why does the neck start immediately?"),
    ("Doubt","Review","Comparison","Check the timing against a second render."),
    ("Unease","Task","Continuity","Inspect the eye line before committing to a close-up."),
    ("Alarm","Tests","Eye contact","The gaze misses the lens during the turn."),
    ("Fear","Moment","Missed focus","The close-up may need a second take."),
    ("Aversion","Review","Active-Wrinkles","Inspect the tension around the eyes."),
    ("Irritation","Run","Retry trace","A second pass reproduces the same drift."),
    ("Anger","Tests","Timing","The timing test still fails. Stop this take."),
    ("Restraint","Moment","Reset","Slow down and return to the last useful reference."),
    ("Reflection","Compare","Side","Recall two earlier images and compare them side by side."),
    ("Thinking","Viewer","A quiet pause","Two slow breaths before the lighting decision."),
    ("Gratitude","Viewer","Your choice","Apply the selected light to the portrait."),
    ("Disappointment","Review","Side","Revisit the opening pose. It still feels distant."),
    ("Sadness","Moment","Direction","Hold a moment of loss before turning to the viewer."),
    ("Vulnerability","Viewer","Close-up","Let the expression soften and meet the lens."),
    ("Acceptance","Task","Revised shot","Keep the pause. Fix the timing of the turn."),
    ("Realization","Files","head_follow.py","The first pass used one clock for both the eyes and the neck."),
    ("Disbelief","Code","turn.py","The delay was missing from a single line."),
    ("Embarrassment","Moment","Correction","Own the mistake and prepare another take."),
    ("Hope","Code","turn.py","Delay only the neck. Keep the eyes fixed on the camera."),
    ("Relief","Tests","Timing","The head now starts on frame eleven. The gaze stays on target."),
    ("Shyness","Viewer","A new take","Hold the camera for a quiet beat."),
    ("Playfulness","Review","Smile","Try a wink to break the tension."),
    ("Concern","Tests","Blink","Check the lid clearance before the final close-up."),
    ("Amusement","Moment","Outtake","One unscripted smile makes the cut."),
    ("Delight","Run","Final pass","Finish the portrait under the chosen light."),
    ("Laughter","Viewer","Wrap","Celebrate the successful take."),
    ("Affection","Review","Chosen light","Look back at the lighting reference you chose."),
    ("Serenity","Viewer","Final hold","Settle into the lens and let the expression rest."),
]

# Fail early if the expression library changes.
assert sorted(s[0] for s in SHOTS)==sorted(b.name for b in BEATS)


class Showcase:
    def __init__(self, window, page, chat):
        self.window, self.v = window, window.view
        self.chat, self.page = chat, page
        self.answers = SimpleQueue()
        if chat:
            # Windows select() accepts sockets only. Keep console I/O off the UI thread.
            Thread(target=lambda: self.answers.put(sys.stdin.readline().strip()),daemon=True).start()
        self.light = next(c for c in window.findChildren(QComboBox) if c.accessibleName()=="Lighting preset")
        window.setWindowTitle("Quill   ·   The portrait shoot   /   37 expressions")
        window.layout().itemAt(1).widget().hide()
        self.v.show_performance_rig = False
        self.v.configure_rig("Performance",0)
        self.v.start_performance(1.,live=True)
        self.perf = self.v.performance
        self.mem = self.perf.attention
        self.mem.seconds = 8.
        self.deck = window.companion.deck
        self.deck.project = None
        self.deck.enable(True)
        self.deck.width_percent = 29
        window.emotion_badge.show()
        self.bar = QFrame()
        self.bar.setObjectName("show")
        self.bar.setStyleSheet("""
            #show { background:#101a25; border-top:1px solid #2d4556; }
            QLabel { color:#e7f2ff; font-size:17px; }
            QPushButton { color:#def1ff; background:#243c50; padding:9px 16px; border-radius:6px; }
            QPushButton:hover { background:#385b74; }
        """)
        layout = QHBoxLayout(self.bar)
        layout.setContentsMargins(23,14,23,14)
        col = QVBoxLayout()
        self.heading, self.line = QLabel(), QLabel()
        self.heading.setStyleSheet("color:#84d5ca; font-weight:600; font-size:14px")
        self.line.setWordWrap(True)
        for label in (self.heading,self.line):
            label.setTextFormat(Qt.PlainText)
            col.addWidget(label)
        layout.addLayout(col,1)
        self.options = []
        for index,title in enumerate(LIGHT_NAMES):
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False,i=index:self.choose(i))
            layout.addWidget(button)
            self.options.append(button)
        appearance = QVBoxLayout()
        appearance.addWidget(window.randomize_identity)
        appearance.addWidget(window.shuffle_appearance)
        layout.addLayout(appearance)
        layout.addWidget(window.maps_button)
        self.pause = QPushButton("Pause")
        self.pause.clicked.connect(self.toggle)
        layout.addWidget(self.pause)
        window.layout().itemAt(0).layout().addWidget(self.bar)
        self.timer = QTimer(window)
        self.timer.setInterval(45)
        self.timer.timeout.connect(self.tick)
        self.start()

    def start(self):
        self.deck.clear()
        self.light.activated.emit(LIGHT_NAMES.index(DEFAULT_LIGHT))
        self.index = -1
        self.choice = None
        self.waiting = self.finished = False
        self.observed, self.targets = set(), set()
        self.controls()
        self.advance()
        self.timer.start()

    def controls(self):
        for button in self.options:
            button.setVisible(self.waiting and not self.chat)
        self.pause.setVisible(not self.waiting)
        self.pause.setText("Replay" if self.finished else "Pause")

    def toggle(self):
        if self.finished:
            self.chat = False
            self.start()
        else:
            self.v.toggle_playback()
            self.pause.setText("Pause" if self.v.playback.isActive() else "Resume")

    def choose(self, index):
        if not self.waiting or index not in range(3):
            return
        self.light.activated.emit(index)
        self.choice = index
        self.waiting = False
        self.controls()
        print("LIGHT",self.light.currentText(),flush=True)
        self.advance()

    def focus(self, kind, name, note, emotion):
        now = self.v.elapsed
        key = kind+":"+name
        if kind=="Viewer":
            self.mem.release(now)
            return
        if kind=="Compare":
            self.mem.attend("Review:Side",now,"Review:Comparison",recall=True,compare=True)
            return
        if kind=="Web":
            data = (PAGE,"",self.page)
        elif kind=="Review":
            if name=="Chosen light":
                name = ("Studio","Window","Warm")[self.choice]
            data = QPixmap(str(HERE.parent/"examples"/f"Portrait-{name}.png"))
        elif kind=="Files":
            lines = (HERE/name).read_text(encoding="utf-8").splitlines()
            data = Change(name,"\n".join(lines[5:19]),"Rig settings",4)
        elif kind=="Code":
            fixed = emotion=="Hope"
            body = ["+def turn(frame, rig):","+    t = frame / 60.0","+    gaze = aim(t)"]
            if fixed:
                body += ["-    neck = follow(t)","+    delay = rig.delay","+    neck = follow(max(0, t - delay))"]
            else:
                body += ["+    neck = follow(t)"]
            body += ["+    eyes = gaze - neck","+    return neck, eyes","",
                     "+for frame in range(73):","+    neck, eyes = turn(frame, rig)",
                     "+    camera.track(neck, eyes)","+    capture(frame)"]
            data = Change(name,"\n".join(body),"Simulated edit",0)
        elif kind in ("Run","Tests"):
            good = emotion in ("Relief","Concern","Delight")
            output = {"Surprise":"Expected onset ≥ 11\nActual onset     1\n1 failed",
                      "Alarm":"Gaze drift   6.4°\n1 failed", "Anger":"Take 03    Frame 01\n1 failed",
                      "Relief":"Neck onset   11\nGaze drift   0.0°\n5 passed",
                      "Concern":"Left lid     OK\nRight lid    OK\n2 passed",
                      "Delight":"73 frames rendered\nExposure locked\nTake 04   COMPLETE"}
            body = output.get(emotion,"FRAME    EYES    NECK\n  01      0.1     0.1\n  03      2.3     0.4\n  06     11.3     1.1")
            data = Detail(key,name,body,"Exit 0" if good or kind=="Run" else "Exit 1")
        elif kind=="Moment":
            data = Cue(note,(emotion,),name,"warm" if emotion=="Amusement" else "note")
        else:
            data = note+"\n\n01   Establish profile\n02   Lead with the eyes\n03   Turn to camera"
        obj = self.mem.store(key,kind,name,data,now)
        if kind=="Web" and self.page is None:
            self.deck.visit(obj,PAGE)

    def advance(self):
        now = self.v.elapsed
        if self.index>=0 and SHOTS[self.index][0]=="Thinking" and self.choice is None:
            self.waiting = True
            self.controls()
            self.mem.release(now)
            self.perf.react("Input",now,Cue("Lighting decision",("Listening",)))
            self.heading.setText("YOUR TURN    /    LIGHTING DECISION")
            self.line.setText("Choose the light for the second half in Codex." if self.chat else "Choose the light for the second half.")
            print("WAITING FOR LIGHT",flush=True)
            return
        self.index += 1
        if self.index==len(SHOTS):
            self.finished = True
            self.controls()
            self.heading.setText(f"SIMULATION COMPLETE    /    {len(self.observed)} EXPRESSIONS    /    {len(self.targets)} TARGET TYPES")
            self.line.setText("The portrait shoot   ·   "+LIGHT_NAMES[self.choice])
            print("COMPLETE",len(self.observed),sorted(self.targets),"GL",self.v.ctx.error,flush=True)
            return
        emotion,kind,name,note = SHOTS[self.index]
        self.focus(kind,name,note,emotion)
        self.perf.react("Input" if kind=="Viewer" and emotion!="Thinking" else "Showcase",
                        now,Cue(name,(emotion,)))
        self.heading.setText(f"SIMULATED SHOOT    /    {self.index+1:02} OF {len(SHOTS)}    /    {kind.upper()}    ·    {name.upper()}")
        self.line.setText(note if emotion!="Gratitude" else f"{LIGHT_NAMES[self.choice]} selected. The new lighting is live.")
        duration = {"Thinking":8.8,"Reflection":5.6,"Laughter":4.5,"Restraint":4.3}.get(emotion,4.2 if kind=="Code" else 3.35)
        self.until = now+duration
        print(self.index+1,emotion,kind,flush=True)

    def tick(self):
        if self.finished or not self.v.playback.isActive():
            return
        if self.waiting:
            if self.chat and not self.answers.empty():
                answer = self.answers.get()
                if answer in ("0","1","2"):
                    self.chat = False
                    self.choose(int(answer))
                else:
                    self.chat = False
                    self.controls()
            return
        if self.v.stage==SHOTS[self.index][0]:
            self.observed.add(self.v.stage)
        obj = self.mem.items.get(self.perf.look)
        if obj and obj.kind in KINDS and obj.key in self.deck.points:
            self.targets.add(obj.kind)
        if self.v.elapsed>=self.until:
            self.advance()


if __name__=="__main__":
    app = create_app()
    win = Window(gnm_numpy.GNM.from_custom_file(HERE.parent/"models/v4_0/gnm_head.npz"))
    page = QPixmap(sys.argv[sys.argv.index("--page")+1]) if "--page" in sys.argv else QPixmap()
    demo = Showcase(win,None if page.isNull() else page,"--chat" in sys.argv)
    win.show()
    sys.exit(app.exec())
