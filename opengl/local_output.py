"""Private per-viewer Qt named pipes for command output. No TCP or log files."""
import os
from pathlib import Path
import re
import uuid

from PySide6.QtCore import QIODevice
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def registry(thread):
    # Markers contain only random endpoint names under the user's data directory.
    base = Path(os.environ.get("LOCALAPPDATA",Path.home()/".local/share"))
    return base/"Quill"/"listeners"/str(uuid.UUID(thread))


class Receiver:
    def __init__(self, thread):
        folder = registry(thread)
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.server = QLocalServer()
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.clients = {}
        self.marker = folder/("gnm-"+uuid.uuid4().hex)
        if not self.server.listen(self.marker.name):
            raise OSError(self.server.errorString())
        try:
            self.marker.touch(mode=0o600,exist_ok=False)
        except OSError:
            self.server.close()
            raise

    def close(self):
        self.server.close()
        for client in self.clients:
            client.abort()
            client.deleteLater()
        self.clients.clear()
        try:
            self.marker.unlink(missing_ok=True)
            self.marker.parent.rmdir()
        except OSError:
            pass

    def rows(self):
        # QWinEventNotifier can still be waiting for the dispatcher when
        # the viewer polls. Accept any signalled pipe without blocking.
        if os.name=="nt" and self.server.isListening():
            self.server.waitForNewConnection(0)
        while self.server.hasPendingConnections():
            client = self.server.nextPendingConnection()
            client.setReadBufferSize(262144)
            self.clients[client] = b""
        for client in list(self.clients):
            if os.name=="nt" and not client.bytesAvailable():
                client.waitForReadyRead(0)
            data = self.clients[client]+bytes(client.readAll())
            rows = data.split(b"\n")
            self.clients[client] = rows.pop()[:4096]
            yield from rows
            if client.state()==QLocalSocket.UnconnectedState:
                del self.clients[client]
                client.deleteLater()


class Sender:
    def __init__(self, name):
        self.socket = QLocalSocket()
        # Qt checks pipe state through its reader during a Windows write.
        mode = QIODevice.ReadWrite if os.name=="nt" else QIODevice.WriteOnly
        self.socket.connectToServer(name,mode)
        if not self.socket.waitForConnected(120):
            raise OSError(self.socket.errorString())

    def send(self, data):
        if self.socket.bytesToWrite()>262144:
            return
        if self.socket.write(data)<0:
            raise OSError(self.socket.errorString())
        self.socket.flush()
        if self.socket.bytesToWrite():
            self.socket.waitForBytesWritten(20)

    def close(self):
        if self.socket.bytesToWrite():
            self.socket.waitForBytesWritten(150)
        self.socket.disconnectFromServer()


def endpoints(thread):
    senders = []
    try:
        for path in registry(thread).iterdir():
            if re.fullmatch("gnm-[0-9a-f]{32}",path.name):
                try:
                    senders.append(Sender(path.name))
                except OSError:
                    pass
    except (OSError,ValueError):
        pass
    return senders
