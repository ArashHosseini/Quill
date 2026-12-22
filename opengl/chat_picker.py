"""Choose one local chat without subscribing to any of the others."""
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from chat_catalog import local_chats


class ChatPicker(QDialog):
    def __init__(self,parent,current,watching=None):
        super().__init__(parent)
        self.current = current
        self.watching = None if watching is None else dict(watching)
        self.choice = None
        self.setWindowTitle("Connect a Codex chat" if watching is None else "Watch other chats")
        self.resize(750,515)
        self.setMinimumSize(540,370)
        self.setStyleSheet("""
            QDialog { background: #101923; }
            QLabel { color: #b6c8d8; }
            QTreeWidget, QLineEdit { background: #15212e; color: #e4edf7;
                border: 1px solid #354654; border-radius: 6px; padding: 5px; }
            QTreeWidget::item { height: 33px; }
            QTreeWidget::item:selected { background: #284766; color: white; }
            QHeaderView::section { background: #15212e; color: #97b5cf; padding: 6px;
                border: none; border-bottom: 1px solid #354654; }
            QPushButton { color: #dce8f3; background: #243648; padding: 8px 14px;
                border: none; border-radius: 6px; }
            QPushButton:hover { background: #344c65; }
            QPushButton#connect:enabled { color: #0c2026; background: #82e3c2; font-weight: bold; }
            QPushButton:disabled { color: #718598; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18,16,18,16)
        layout.setSpacing(10)
        heading = QLabel(self.windowTitle())
        heading.setStyleSheet("font-size:20px; font-weight:600; color:#f0f5fc")
        layout.addWidget(heading)
        note = QLabel("Only the selected local chat drives the face. Switching clears the current previews and pins.")
        if watching is not None:
            note.setText("Choose up to three other chats for status and input alerts. Their previews stay hidden. The list resets when you leave Live AI Companion.")
        note.setWordWrap(True)
        layout.addWidget(note)
        top = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search by chat name, project or thread ID")
        self.query.setClearButtonEnabled(True)
        top.addWidget(self.query)
        refresh = QPushButton("Refresh")
        refresh.setAutoDefault(False)
        refresh.clicked.connect(self.reload)
        top.addWidget(refresh)
        layout.addLayout(top)
        self.rows = QTreeWidget()
        self.rows.setAccessibleName("Available Codex chats")
        self.rows.setHeaderLabels(["Conversation","Project","Last activity"])
        self.rows.setRootIsDecorated(False)
        self.rows.setUniformRowHeights(True)
        self.rows.header().setStretchLastSection(False)
        self.rows.header().setSectionResizeMode(0,QHeaderView.Stretch)
        self.rows.setColumnWidth(1,146)
        self.rows.setColumnWidth(2,157)
        self.rows.setTextElideMode(Qt.ElideRight)
        layout.addWidget(self.rows,1)
        self.info = QLabel()
        self.info.setTextFormat(Qt.PlainText)
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        bottom = QHBoxLayout()
        disconnect = QPushButton("Disconnect")
        disconnect.setEnabled(bool(current))
        disconnect.setVisible(watching is None)
        disconnect.setAutoDefault(False)
        disconnect.clicked.connect(self.accept)
        bottom.addWidget(disconnect)
        bottom.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        bottom.addWidget(cancel)
        self.connect_button = QPushButton("Connect" if watching is None else "Apply")
        self.connect_button.setObjectName("connect")
        self.connect_button.setDefault(True)
        self.connect_button.clicked.connect(self.choose)
        bottom.addWidget(self.connect_button)
        layout.addLayout(bottom)
        if watching is None:
            self.rows.itemDoubleClicked.connect(self.choose)
        else:
            self.rows.itemChanged.connect(self.check_chat)
        self.rows.currentItemChanged.connect(self.update_selection)
        self.query.textChanged.connect(self.filter)
        self.reload()
        self.query.setFocus()

    def reload(self):
        self.rows.clear()
        for chat in local_chats():
            if self.watching is not None and chat.id==self.current:
                continue
            label = chat.title
            if chat.id==self.current:
                label = "●   "+label
            time = datetime.fromtimestamp(chat.modified).strftime("%Y-%m-%d  %H:%M")
            item = QTreeWidgetItem(self.rows,[label,chat.folder,time])
            item.setData(0,Qt.UserRole,chat)
            if self.watching is not None:
                item.setCheckState(0,Qt.Checked if chat.id in self.watching else Qt.Unchecked)
            if chat.id==self.current:
                item.setForeground(0,QColor("#82e3c2"))
            item.setToolTip(0,chat.id)
            item.setToolTip(1,chat.project)
        self.filter()

    def check_chat(self, item, column):
        chat = item.data(0,Qt.UserRole)
        if column!=0 or not chat or item.data(0,Qt.CheckStateRole) is None:
            return
        if item.checkState(0)==Qt.Checked:
            self.watching[chat.id] = chat
        else:
            self.watching.pop(chat.id,None)
        self.update_selection()

    def filter(self):
        words = self.query.text().casefold().split()
        first = current = None
        for i in range(self.rows.topLevelItemCount()):
            item = self.rows.topLevelItem(i)
            chat = item.data(0,Qt.UserRole)
            text = f"{chat.title} {chat.project} {chat.id}".casefold()
            match = all(word in text for word in words)
            item.setHidden(not match)
            if match:
                first = first or item
                if chat.id==self.current:
                    current = item
        self.rows.setCurrentItem(current or first)
        self.update_selection()

    def update_selection(self):
        if self.watching is not None:
            count = len(self.watching)
            self.connect_button.setEnabled(count<=3)
            self.info.setText(f"{count} of 3 chats selected" if count<=3 else "Choose at most three chats.")
            return
        item = self.rows.currentItem()
        enabled = item is not None and not item.isHidden()
        self.connect_button.setEnabled(enabled)
        if enabled:
            chat = item.data(0,Qt.UserRole)
            status = "Selected chat" if chat.id==self.current else "Connect to"
            self.info.setText(f"{status}   ·   {chat.title}   ·   {chat.id[:13]}…")
        elif self.rows.topLevelItemCount():
            self.info.setText("No matching chats. Try a different name or project.")
        else:
            self.info.setText("No local chat feeds found. Open a conversation in Codex and refresh.")

    def choose(self):
        if self.connect_button.isEnabled():
            self.choice = self.watching if self.watching is not None else self.rows.currentItem().data(0,Qt.UserRole)
            self.accept()
