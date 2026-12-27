"""Offline visual and interaction check for the redesigned Tkinter UI."""
import ctypes
from pathlib import Path
import sys
import tkinter as tk

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "程序"))
import MusicDownloader as module
from PIL import ImageGrab

ctypes.windll.user32.SetProcessDPIAware()
root = tk.Tk()
app = module.App(root)
root.update()
assert abs(float(root.tk.call("tk", "scaling")) - app.dpi / 72.0) < 0.001
assert app.dpi >= 96
print(f"Native DPI: {app.dpi}; Tk scaling: {float(root.tk.call('tk', 'scaling')):.3f}")
assert root.winfo_width() >= 1180
assert root.winfo_height() >= 840
assert app.btn_start.enabled and not app.btn_stop.enabled
# Settings must remain visible instead of pushing the action buttons off-screen.
root.update()
assert app.download_controls.winfo_rooty() + app.download_controls.winfo_height() <= app.btn_start.master.master.winfo_rooty() + app.btn_start.master.master.winfo_height()
app.var_one.set("晴天 - 周杰伦")
app.add_one()
assert app.get_text() == "晴天 - 周杰伦"
assert app.var_one.get() == ""
assert app.var_count.get() == "1 首歌曲"
app.var_one.set("Lover - Taylor Swift")
app.song_entry.focus_set()
app.song_entry.event_generate("<Return>")
root.update()
assert len(app.get_text().splitlines()) == 2
app.clear_list()
assert not app.get_text()
app.txt.insert("1.0", "周杰伦 - 晴天\nTaylor Swift - Lover\nNewJeans - Ditto")
app.refresh_summary()
for i, (title, artist) in enumerate((("晴天", "周杰伦"), ("Lover", "Taylor Swift"), ("Ditto", "NewJeans")), 1):
    iid = app.tree.insert("", "end", values=(i, title, artist, "—", "排队中"))
    app.iid_map[f"{title} - {artist}"] = iid
app.refresh_empty_state()
app.update_row("周杰伦 - 晴天", {"matched": {"title": "晴天", "singer": "周杰伦"}, "downloaded": True})
app.update_row("Taylor Swift - Lover", {"matched": {"title": "Lover", "singer": "Taylor Swift"}, "quark": "https://example.invalid"})
app.update_row("NewJeans - Ditto", {"matched": {}, "status": "low_confidence"})
app.pb["value"] = 66
app.var_status.set("2/3  正在匹配你的音乐收藏")
root.update()
ImageGrab.grab((root.winfo_rootx(), root.winfo_rooty(),
                root.winfo_rootx() + root.winfo_width(),
                root.winfo_rooty() + root.winfo_height())).save(ROOT / "界面预览.png")
# Empty-state rendering must be usable as well.
app.clear_list()
root.update()
ImageGrab.grab((root.winfo_rootx(), root.winfo_rooty(),
                root.winfo_rootx() + root.winfo_width(),
                root.winfo_rooty() + root.winfo_height())).save(ROOT / "界面空状态.png")
root.destroy()
print("UI smoke check passed")
