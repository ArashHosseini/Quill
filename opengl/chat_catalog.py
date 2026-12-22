"""Read-only list of named user conversations with local Codex event feeds."""
from contextlib import closing
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sqlite3
from uuid import UUID


@dataclass(frozen=True)
class Chat:
    id: str
    title: str
    project: str
    modified: float

    @property
    def folder(self):
        return Path(self.project).name or self.project or "—"


def _metadata(home):
    # Codex also indexes internal workers and archived threads. A title alone
    # does not distinguish a user chat from a background worker.
    databases = sorted(home.glob("state_*.sqlite"), key=lambda p:p.stat().st_mtime, reverse=True)
    for path in databases:
        if path.is_symlink():
            continue
        try:
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.12)) as db:
                columns = {r[1] for r in db.execute("PRAGMA table_info(threads)")}
                if not {"source","archived","id","cwd"} <= columns:
                    continue
                title = "coalesce(nullif(name,''),title)" if {"name","title"}<=columns else (
                    "title" if "title" in columns else "''")
                user = "source IN ('cli','vscode','appServer','app_server','desktop')"
                if "thread_source" in columns:
                    user = f"(thread_source IN ('user','agent_created_thread') OR (thread_source IS NULL AND {user}))"
                sql = f"SELECT id, substr({title},1,180), cwd FROM threads WHERE archived=0 AND {user}"
                return {uid: (name,project) for uid,name,project in db.execute(sql)}
        except sqlite3.Error:
            continue
    return None


def _fallback_names(home):
    names = {}
    try:
        with (home/"session_index.jsonl").open("rb") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                    if isinstance(row,dict) and isinstance(row.get("id"),str):
                        names[row["id"]] = row.get("thread_name")
                except (ValueError,RecursionError):
                    continue
    except OSError:
        pass
    return names


def _header(path,uid,names):
    # On older installations use only the session header for classification.
    with path.open("rb") as stream:
        row = json.loads(stream.readline(256*1024))
    if not isinstance(row,dict) or row.get("type")!="session_meta":
        return None
    data = row.get("payload")
    if not isinstance(data,dict) or data.get("id")!=uid or data.get("source") not in (
            "cli","vscode","appServer","app_server","desktop"):
        return None
    return names.get(uid), data.get("cwd")


def local_chats(home=None):
    home = Path(home or os.environ.get("CODEX_HOME") or Path.home()/".codex").absolute()
    root = home/"sessions"
    chats = {}
    try:
        metadata = _metadata(home)
        names = _fallback_names(home) if metadata is None else {}
        for path in root.glob("????/??/??/rollout-*.jsonl"):
            uid = path.stem[-36:]
            try:
                if not path.stem.endswith("-"+uid) or str(UUID(uid)) != uid:
                    continue
                if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
                    continue
                row = metadata.get(uid) if metadata is not None else _header(path,uid,names)
                if row is None:
                    continue
                name, project = row
                title = " ".join(name.split())[:180] if isinstance(name,str) else ""
                chats[uid] = Chat(uid,title or "Untitled chat",project if isinstance(project,str) else "",
                                  path.stat().st_mtime)
            except (OSError,ValueError,RuntimeError,RecursionError):
                continue
    except OSError:
        pass
    return sorted(chats.values(),key=lambda c:c.modified,reverse=True)
