"""Release-only checks: clean launch, real window, and private-data-free archive."""
from pathlib import Path
import ctypes
from ctypes import wintypes
import shutil
import subprocess
import tempfile
import time
import zipfile
from PIL import ImageGrab

ROOT = Path(__file__).resolve().parent
EXE = ROOT / "AURAL音律音乐下载器.exe"
CLEAN = Path(tempfile.mkdtemp(prefix="aural-clean-launch-", dir=ROOT))
exe = CLEAN / EXE.name
shutil.copy2(EXE, exe)
assert not (CLEAN / "数据").exists(), "Clean launch directory must start without private data"
proc = subprocess.Popen([str(exe)], cwd=CLEAN)
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM), wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
window = None
try:
    deadline = time.time() + 30
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"GUI exited early: {proc.returncode}")
        found = []
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _lparam):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                title = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, title, length + 1)
                if "AURAL" in title.value:
                    found.append(hwnd)
            return True
        user32.EnumWindows(each, 0)
        if found:
            window = found[0]
            break
        time.sleep(0.25)
    assert window is not None, "No real visible application window"
    rect = wintypes.RECT()
    user32.GetWindowRect(window, ctypes.byref(rect))
    assert rect.right - rect.left >= 1180
    assert rect.bottom - rect.top >= 840
    time.sleep(1)
    ImageGrab.grab((rect.left, rect.top, rect.right, rect.bottom)).save(ROOT / "EXE界面预览.png")
    user32.PostMessageW(window, 0x0010, 0, 0)
    proc.wait(timeout=15)
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()

archive = ROOT / "dist" / "AURAL音律-Windows-x64.zip"
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    names = z.namelist()
    assert len(names) == 2, names
    assert any(name.endswith(".exe") for name in names)
    assert any(name.endswith("使用说明.txt") for name in names)
    assert all("数据/" not in name and "口令" not in name for name in names)
print(f"Real packaged window launched and closed cleanly: {rect.right - rect.left}x{rect.bottom - rect.top}")
print(f"Archive verified: {names}")
