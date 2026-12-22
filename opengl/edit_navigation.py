"""Jump between changed regions in the companion's expanded code preview."""
from bisect import bisect_right
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget


@dataclass(frozen=True)
class Region:
    """Inclusive document block numbers, independent of wrapping and zoom."""
    first: int
    last: int

    def contains(self, block):
        return self.first <= block <= self.last


def regions(rows):
    """Combine neighboring additions and deletions into one review stop."""
    result = []
    first = previous = None
    for block, _, _ in rows:
        if first is None:
            first = block
        elif block > previous + 1:
            result.append(Region(first, previous))
            first = block
        previous = block
    if first is not None:
        result.append(Region(first, previous))
    return result


class EditNavigation(QWidget):
    """Access every changed region, including those skipped by a quick scan."""
    selected = Signal(object)
    replay = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.groups = []
        self.starts = []
        self.index = 0
        self.setObjectName("editNavigation")
        self.setStyleSheet("""
            QWidget#editNavigation { background:#152332; border-radius:6px; }
            QLabel { color:#bcd3ec; font-weight:600; }
            QPushButton { color:#e4edf7; padding:6px 12px;
                          background:#293f55; border:0; border-radius:5px; }
            QPushButton:hover { background:#37516b; }
            QPushButton:disabled { color:#748497; background:#1b2b3c; }
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        self.position = QLabel()
        self.position.setAccessibleName("Current change")
        layout.addWidget(self.position)
        layout.addStretch()

        self.previous = self.button("↑  Previous", "Previous change", layout)
        self.next = self.button("↓  Next", "Next change", layout)
        self.restart = self.button("Replay edit", "Replay the entire edit", layout)
        self.previous.clicked.connect(lambda: self.move_by(-1))
        self.next.clicked.connect(lambda: self.move_by(1))
        self.restart.clicked.connect(lambda: self.replay.emit())
        self.bind("Alt+Up", self.previous)
        self.bind("Alt+Down", self.next)
        self.reset([])

    @staticmethod
    def button(text, description, layout):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.setAccessibleName(description)
        button.setToolTip(description)
        layout.addWidget(button)
        return button

    def bind(self, keys, button):
        shortcut = QShortcut(QKeySequence(keys), self)
        shortcut.setContext(Qt.WindowShortcut)
        shortcut.activated.connect(button.click)
        button.setToolTip(f"{button.accessibleName()} ({keys})")

    def reset(self, rows):
        self.groups = regions(rows)
        self.starts = [group.first for group in self.groups]
        self.index = 0
        self.refresh()

    def track(self, block):
        """Update the counter as the animated gaze crosses a region boundary."""
        index = bisect_right(self.starts, block) - 1
        if index >= 0 and index != self.index:
            self.index = index
            self.refresh()

    def move_by(self, delta):
        index = self.index + delta
        if 0 <= index < len(self.groups):
            self.index = index
            self.refresh()
            self.selected.emit(self.groups[index])

    def refresh(self):
        count = len(self.groups)
        self.previous.setEnabled(self.index > 0)
        self.next.setEnabled(self.index + 1 < count)
        self.restart.setEnabled(bool(count))
        if count:
            self.position.setText(f"Change {self.index + 1} of {count}")
        else:
            self.position.setText("No changed lines")
