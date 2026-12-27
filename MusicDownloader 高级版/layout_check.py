"""Check hierarchy bounds and log exact sizes for the flat desktop layout."""
from pathlib import Path
import sys
import tkinter as tk
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "程序"))
import MusicDownloader as module
root = tk.Tk()
app = module.App(root)
root.update()
issues = []
for size in ((round(1360 * app.ui_scale), round(900 * app.ui_scale)),
             (round(1200 * app.ui_scale), round(880 * app.ui_scale))):
    root.geometry(f"{size[0]}x{size[1]}+0+0")
    root.update()
    lines = []
    def walk(widget, prefix=""):
        for child in widget.winfo_children():
            if not child.winfo_ismapped():
                continue
            parent = child.master
            info = (f"{child.winfo_class()} {child.winfo_width()}x{child.winfo_height()} "
                    f"at {child.winfo_x()},{child.winfo_y()}")
            lines.append(info)
            if child.winfo_x() < 0 or child.winfo_y() < 0 or child.winfo_x() + child.winfo_width() > parent.winfo_width() + 1 or child.winfo_y() + child.winfo_height() > parent.winfo_height() + 1:
                issues.append((size, parent.winfo_class(), info, f"parent {parent.winfo_width()}x{parent.winfo_height()}"))
            walk(child)
    walk(root)
    (ROOT / f"layout-{size[0]}.txt").write_text("\n".join(lines), encoding="utf-8")
root.destroy()
if issues:
    for issue in issues:
        print("OUTSIDE:", issue)
    raise SystemExit(1)
print("All mapped widget bounds are inside their immediate parents at both window sizes")
