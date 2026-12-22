"""Mirror a single explicitly launched command to local viewers of this thread."""
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import uuid

from activity_details import Detail, clean


USE_QT = sys.platform=="win32" or os.getenv("GNM_TERMINAL_TRANSPORT")=="qt"


def directory(thread):
    return Path("/tmp") / f"gnm-live-{os.getuid()}-{uuid.UUID(thread)}"


def private(path):
    info = path.lstat()
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077


class LivePipe:
    """Use Qt named pipes on Windows and private POSIX FIFOs on Linux."""
    def __init__(self):
        self.fd = None
        self.receiver = None
        self.partial = b""
        self.items = {}
        self.video_request = None

    def open(self, thread):
        if self.fd is not None or self.receiver is not None or not thread:
            return
        try:
            if USE_QT:
                from local_output import Receiver
                self.receiver = Receiver(thread)
                return
            root = directory(thread)
            root.mkdir(mode=0o700, exist_ok=True)
            if not private(root):
                return
            self.path = root / (uuid.uuid4().hex+".fifo")
            os.mkfifo(self.path, 0o600)
            self.fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW)
        except (OSError, ValueError):
            return

    def close(self):
        if self.receiver is not None:
            self.receiver.close()
            self.receiver = None
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
            try:
                self.path.unlink(missing_ok=True)
                self.path.parent.rmdir()
            except OSError:
                pass
        self.partial = b""
        self.items.clear()
        self.video_request = None

    def read_rows(self):
        if self.receiver is not None:
            return self.receiver.rows()
        if self.fd is None:
            return ()
        for _ in range(32):
            try:
                self.partial += os.read(self.fd, 8192)
            except BlockingIOError:
                break
        rows = self.partial.split(b"\n")
        self.partial = rows.pop()[:4096]
        return rows

    def poll(self):
        updated = {}
        for row in self.read_rows():
            try:
                packet = json.loads(row)
                if (isinstance(packet, list) and len(packet) == 2 and packet[0] == "PlayVideo"
                        and isinstance(packet[1], str) and len(packet[1]) <= 2048):
                    self.video_request = packet[1]
                    continue
                key, uid, label, chunk, code = packet
                if key not in ("Run","Tests") or not all(isinstance(s, str) for s in (uid,label,chunk)):
                    continue
                if code is not None and type(code) is not int:
                    continue
            except (TypeError, ValueError, RecursionError):
                continue
            if key not in self.items or uid != self.items[key].id:
                self.items[key] = Detail(uid, label, status="Running", mirrored=True)
            item = self.items[key]
            item.text = (item.text + clean(chunk))[-32000:]
            if code is not None:
                item.status = f"Exit {code}"
            updated[key] = item
        return updated


def listeners(thread):
    if USE_QT:
        from local_output import endpoints
        return endpoints(thread)
    pipes = []
    try:
        root = directory(thread)
        if private(root):
            for path in root.glob("*.fifo"):
                try:
                    if stat.S_ISFIFO(path.lstat().st_mode):
                        pipes.append(os.open(path, os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW))
                except OSError:
                    continue
    except (OSError, ValueError):
        pass
    return pipes


def request_video(argv):
    if len(argv) != 1:
        sys.exit("Usage: companion_run.py --play-video VIDEO")
    path = Path(argv[0]).absolute()
    if not path.is_file() or path.suffix.lower() not in (".mp4", ".mov", ".webm", ".m4v"):
        sys.exit("Choose a local MP4, MOV, M4V or WebM file in the paired project.")
    packet = (json.dumps(["PlayVideo", str(path)], ensure_ascii=False)+"\n").encode()
    if len(packet) > 4096:
        sys.exit("Video path is too long.")
    if USE_QT:
        from PySide6.QtCore import QCoreApplication
        application = QCoreApplication.instance() or QCoreApplication([])
    delivered = False
    for target in listeners(os.getenv("CODEX_THREAD_ID","")):
        try:
            if USE_QT:
                target.send(packet)
            else:
                os.write(target, packet)
            delivered = True
        except OSError:
            pass
        finally:
            target.close() if USE_QT else os.close(target)
    if not delivered:
        sys.exit("Connect this chat in Live AI Companion and enable activity targets.")
    print("Requested video playback in Quill.")
    return 0


def run(argv):
    if argv[:1] == ["--play-video"]:
        return request_video(argv[1:])
    tests = argv[:1] == ["--tests"]
    if tests:
        argv = argv[1:]
    if argv[:1] == ["--"]:
        argv = argv[1:]
    if not argv:
        sys.exit("Usage: companion_run.py [--tests] COMMAND [ARG ...]")
    if USE_QT:
        from PySide6.QtCore import QCoreApplication
        application = QCoreApplication.instance() or QCoreApplication([])
    pipes = listeners(os.getenv("CODEX_THREAD_ID",""))
    if not pipes:
        if sys.platform=="win32":
            return subprocess.call(argv)
        os.execvp(argv[0], argv)
    key = "Tests" if tests else "Run"
    uid = uuid.uuid4().hex
    label = Path(argv[0]).name[:48]

    def disconnect(fd):
        if USE_QT:
            fd.close()
        else:
            os.close(fd)

    def send(text, code=None):
        # Each line is a single atomic FIFO write, including its delimiter.
        payload = (json.dumps([key,uid,label,text,code],ensure_ascii=False)+"\n").encode()
        if len(payload)>4096:
            send(text[:len(text)//2])
            send(text[len(text)//2:], code)
            return
        for fd in pipes.copy():
            try:
                if USE_QT:
                    fd.send(payload)
                else:
                    os.write(fd, payload)
            except BlockingIOError:
                pass  # A paused viewer must never block the command.
            except OSError:
                disconnect(fd)
                pipes.remove(fd)

    send("")
    try:
        child = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 env=dict(os.environ, PYTHONUNBUFFERED="1"))
    except OSError as error:
        send(str(error), 127)
        sys.exit(str(error))
    for line in child.stdout:
        sys.stdout.buffer.write(line)
        sys.stdout.buffer.flush()
        send(clean(line.decode("utf-8","replace")))
    code = child.wait()
    send("",code)
    for fd in pipes:
        disconnect(fd)
    return code if code >= 0 else 128-code


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
