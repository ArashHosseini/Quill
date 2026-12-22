"""Offline Windows path semantics, renderer selection and Companion checks."""
import json
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from activity_details import filenames
from chat_activity import tool_activity
from coarticulation import PHONES, GESTURES, GLIDES
from page_snapshot import public_host
from portrait import bridge_config
from preview_data import SavedFiles, allowed, edit_event, relative_name


class PortTests(unittest.TestCase):
    def test_interop(self):
        for windows, suffix, name, sdk in (
            (True, "win32", "gnm_ngx.dll", "Windows_x86_64"),
            (False, "fd", "gnm_ngx.so", "Linux_x86_64"),
        ):
            extensions, library, path = bridge_config(windows)
            self.assertEqual(extensions, {f"GL_EXT_memory_object_{suffix}",f"GL_EXT_semaphore_{suffix}"})
            self.assertEqual(library, name)
            self.assertEqual(path.parts[-3:], ("lib",sdk,"rel"))

    def test_native_paths(self):
        root = PureWindowsPath(r"C:\Users\Sample\My Project")
        for path in (r"\\?\C:\Users\Sample\My Project\src\rig.cs", r".\src\rig.cs",
                     r"c:/users/Sample/My Project/src/rig.cs"):
            self.assertEqual(relative_name(path,root),"src/rig.cs")
        for path in (r"\\example\share\rig.cs", r"D:\Tools\test.py", r"..\other.py",
                     r"\outside.py", r"C:private.py", r"visible.py:hidden.py", r"src\.hidden\file.py"):
            self.assertIsNone(relative_name(path,root),path)
        self.assertFalse(allowed(r"..\other.py"))

    def test_powershell(self):
        root = PureWindowsPath(r"C:\Projects\Avatar")
        command = r"Set-Content -Path 'src\view model.cs' -Value 'class Model {}'"
        self.assertEqual(tool_activity("shell_command",command),"Code")
        self.assertEqual(edit_event(json.dumps(dict(command=command)), root),("src/view model.cs",))
        self.assertEqual(tool_activity("shell_command",r"Get-Content .\src\rig.ps1"),"Files")
        self.assertEqual(filenames(r"Get-Content .\src\rig.ps1"),("src/rig.ps1",))
        self.assertEqual(tool_activity("shell_command","dotnet test"),"Tests")

    def test_windows_read(self):
        root = PureWindowsPath(r"C:\Projects\Avatar")
        for raw, expected in ((r".\src\face model.cs",("src/face model.cs",)),
                              (r"D:\Somewhere\private file.cs",()),
                              (r"\\server\share\external.cs",())):
            cmd = json.dumps(dict(command=f"Get-Content -LiteralPath '{raw}'"))
            self.assertEqual(filenames(cmd,root=root),expected)

    def test_powershell_text(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root/"test.ps1"
            source = SavedFiles(root)
            for enc in ("utf-16","utf-8-sig","utf-8"):
                script.write_bytes("Write-Output 'Hallo ü'\r\n".encode(enc))
                self.assertEqual(source.read("test.ps1"),"Write-Output 'Hallo ü'\n")
            script.write_bytes(b"abc\0binary")
            self.assertIsNone(source.read("test.ps1"))

    def test_windows_patch(self):
        root = PureWindowsPath(r"D:\Code\demo")
        patchtext = "*** Begin Patch\r\n*** Update File: D:\\Code\\demo\\lib\\main.py\r\n@@\r\n-a\r\n+b\r\n*** End Patch"
        result = edit_event(patchtext,root)
        self.assertEqual(result.excerpts,(("lib/main.py","Patch","@@\n-a\n+b"),))

    def test_dns_fails_closed(self):
        with patch("page_snapshot.socket.getaddrinfo",side_effect=OSError):
            self.assertFalse(public_host("test.example"))
        records = [(0,0,0,None,(a,443)) for a in ("1.1.1.1","127.0.0.1")]
        with patch("page_snapshot.socket.getaddrinfo", return_value=records):
            self.assertFalse(public_host("test.example"))

    def test_phoneme_targets(self):
        self.assertFalse(set(PHONES.values())-GESTURES.keys()-GLIDES.keys())
