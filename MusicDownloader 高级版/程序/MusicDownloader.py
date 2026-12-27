# -*- coding: utf-8 -*-
"""
音乐下载器 - 图形界面
输入歌名回车 -> 加入队列 -> 点开始 -> 自动搜索匹配并下载
下载引擎: aac_engine.py (AAC音乐网 www.aac.cx)
"""
import json
import os
import queue
import subprocess
import sys
import threading
import traceback
import webbrowser

# Opt in before Tk initializes; otherwise Windows stretches the entire GUI bitmap.
from dpi_support import enable_windows_dpi_awareness
enable_windows_dpi_awareness()

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

# 目录约定: 代码放 程序/, 运行时数据放 数据/, 用户要碰的东西(口令/下载产物/bat)
# 一律留在项目根目录, 这样根目录只暴露真正会用到的那几个文件。
APP_DIR = os.path.dirname(os.path.abspath(__file__))        # 程序/
ROOT_DIR = os.path.dirname(APP_DIR)                          # 项目根
if getattr(sys, "frozen", False):
    ROOT_DIR = os.path.dirname(os.path.abspath(sys.executable))
DATA_DIR = os.path.join(ROOT_DIR, "数据")                    # 状态与配置
os.makedirs(DATA_DIR, exist_ok=True)
sys.path.insert(0, APP_DIR)

import aac_engine  # noqa: E402

PWD_FILE = os.path.join(ROOT_DIR, "口令.txt")
PLAYLIST_FILE = os.path.join(ROOT_DIR, "歌单.txt")
CONFIG_FILE = os.path.join(DATA_DIR, "gui_config.json")
DEFAULT_OUT = os.path.join(ROOT_DIR, "音乐下载")

LOG_MAX_LINES = 4000


from ui_view import ModernUI


class App(ModernUI):
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.stop_flag = False
        self.user_stopped = False
        self.running = False
        self.quark_running = False
        self.entries = []
        self.iid_map = {}
        self.cfg = self.load_config()

        root.title("AURAL 音律 · 音乐下载器")
        from dpi_support import window_dpi
        scale = window_dpi(root) / 96.0
        width = min(round(1360 * scale), root.winfo_screenwidth() - round(80 * scale))
        height = min(round(850 * scale), root.winfo_screenheight() - round(100 * scale))
        root.geometry(f"{width}x{height}")
        root.minsize(min(round(1200 * scale), width), min(round(840 * scale), height))
        try:
            ico = os.path.join(APP_DIR, "aural.ico")
            if os.path.isfile(ico):
                root.iconbitmap(ico)
        except tk.TclError:
            pass
        self.style_ui()
        self.build_ui()
        self.root.after(120, self.pump)

    # ---------- 配置 ----------
    def load_config(self):
        cfg = {"out_dir": DEFAULT_OUT, "quality": "320",
               "links_only": False, "remember_pwd": False,
               "pwd": "", "last_list": ""}
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, encoding="utf-8") as f:
                    cfg.update(json.load(f))
            except Exception:
                pass
        return cfg

    def save_config(self):
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    # ---------- 界面 ----------
    def bind_menu(self, widget):
        m = tk.Menu(widget, tearoff=0)
        m.add_command(label="粘贴", command=lambda: widget.event_generate("<<Paste>>"))
        m.add_command(label="全选", command=lambda: (widget.tag_add("sel", "1.0", "end"),
                                                     widget.focus_set()))
        m.add_separator()
        m.add_command(label="清空", command=self.clear_list)
        widget.bind("<Button-3>", lambda ev: m.tk_popup(ev.x_root, ev.y_root))

    # ---------- 小工具 ----------
    def read_pwd_file(self):
        if os.path.exists(PWD_FILE):
            try:
                return open(PWD_FILE, encoding="utf-8").read().strip()
            except Exception:
                return ""
        return ""

    def toggle_pwd(self):
        self.pwd_entry.config(show="" if self.var_show.get() else "*")

    def pick_dir(self):
        d = filedialog.askdirectory(initialdir=self.var_out.get() or ROOT_DIR)
        if d:
            self.var_out.set(d)

    def update_count(self):
        self.refresh_summary()

    def get_text(self):
        return self.txt.get("1.0", "end-1c")

    def add_one(self):
        v = self.var_one.get().strip()
        if not v:
            return
        cur = self.get_text()
        self.txt.insert("end", ("\n" if cur and not cur.endswith("\n") else "") + v)
        self.var_one.set("")
        self.txt.see("end")
        self.refresh_summary()
        self.refresh_playlist_hint()

    def clear_list(self):
        self.txt.delete("1.0", "end")
        self.tree.delete(*self.tree.get_children())
        self.iid_map.clear()
        self.refresh_summary()
        self.refresh_empty_state()

    def load_file(self):
        path = filedialog.askopenfilename(
            title="导入歌单", initialdir=ROOT_DIR,
            filetypes=[("文本歌单", "*.txt"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8-sig") as f:
                data = f.read()
        except UnicodeDecodeError:
            with open(path, encoding="gb18030") as f:
                data = f.read()
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", data)
        self.refresh_summary()
        self.refresh_playlist_hint()
        self.append_log(f"已导入歌单: {Path(path).name}")

    def save_file(self):
        with open(PLAYLIST_FILE, "w", encoding="utf-8") as f:
            f.write(self.get_text().strip() + "\n")
        messagebox.showinfo("已保存", PLAYLIST_FILE)

    def open_out(self):
        d = self.var_out.get() or DEFAULT_OUT
        os.makedirs(d, exist_ok=True)
        self.open_path(d)

    def open_report(self):
        p = os.path.join(self.var_out.get() or DEFAULT_OUT, "夸克网盘链接.html")
        if os.path.exists(p):
            webbrowser.open("file:///" + p.replace("\\", "/"))
        else:
            messagebox.showinfo("提示", f"还没有生成清单：{p}")

    @staticmethod
    def open_path(p):
        try:
            os.startfile(p)
        except Exception:
            try:
                subprocess.Popen(["explorer", p])
            except Exception:
                pass

    # ---------- 下载流程 ----------
    def start(self):
        if self.running:
            return
        entries = aac_engine.parse_playlist_text(self.get_text())
        if not entries:
            messagebox.showwarning("空的", "先在上方输入或粘贴至少一首歌。")
            return

        pwd = self.var_pwd.get().strip()
        if pwd:
            self.var_status.set("正在校验口令…")
            self.root.update_idletasks()
            ok, msg = self.check_pwd(pwd)
            if not ok:
                self.append_log(f"口令校验失败: {msg}")
                if not messagebox.askyesno(
                        "口令不对",
                        f"站点返回：{msg}\n\n"
                        "继续的话只能收集网盘链接（直链额度用不了）。\n仍要继续？"):
                    self.var_status.set("已取消")
                    return
            else:
                self.append_log(f"口令校验通过: {msg}")
        if self.var_remember.get():
            with open(PWD_FILE, "w", encoding="utf-8") as f:
                f.write(pwd)
        self.cfg.update({"out_dir": self.var_out.get(), "quality": self.var_q.get(),
                         "links_only": self.var_mode.get() == "links",
                         "auto_quark": self.var_auto.get(),
                         "remember_pwd": self.var_remember.get(),
                         "pwd": pwd if self.var_remember.get() else "",
                         "last_list": self.get_text()})
        self.save_config()

        self.entries = entries
        self.iid_map.clear()
        self.tree.delete(*self.tree.get_children())
        for i, e in enumerate(entries, 1):
            iid = self.tree.insert("", "end", values=(i, e["title"], e["artist"], "—", "排队中"))
            self.iid_map[f'{e["title"]} - {e["artist"]}'] = iid
        self.refresh_empty_state()

        self.output_tabs.select(0)
        self.running = True
        self.stop_flag = False
        self.user_stopped = False
        self.btn_start.config(state="disabled")
        self.btn_stop.config(state="normal")
        self.pb["value"] = 0
        self.var_status.set("开始…")
        self.log.delete("1.0", "end")

        opts = {
            "pwd": pwd,
            "quality": self.var_q.get(),
            "links_only": self.var_mode.get() == "links",
            "out_dir": self.var_out.get() or DEFAULT_OUT,
            "state_file": os.path.join(DATA_DIR, "aac_state.json"),
            "log": lambda m: self.q.put(("log", m)),
            "progress": lambda d, t, x: self.q.put(("prog", (d, t, x))),
            "record": lambda k, r, e: self.q.put(("rec", (k, r, e))),
            "should_stop": lambda: self.stop_flag,
        }
        threading.Thread(target=self.worker, args=(entries, opts), daemon=True).start()

    def worker(self, entries, opts):
        try:
            _state, summary = aac_engine.run_batch(entries, opts)
            self.q.put(("done", summary))
        except Exception as ex:
            self.q.put(("log", "运行出错: %s\n%s" % (ex, traceback.format_exc())))
            self.q.put(("done", {"total": len(entries), "matched": 0,
                                 "downloaded": 0, "out_dir": opts["out_dir"],
                                 "error": True}))

    def stop(self):
        if self.running:
            self.stop_flag = True
            self.user_stopped = True
            self.var_status.set("正在停止…")

    # ---------- 网盘自动下载 ----------
    # 装了 selenium 的解释器。默认指一个隔离 venv; 换机器/换环境时用环境变量
    # MUSICDL_PYTHON 覆盖, 找不到就自动回退到当前解释器(见 find_py_with_selenium)。
    VENV_PY = (os.environ.get("MUSICDL_PYTHON")
               or r"C:\Users\303\.workbuddy\binaries\python\envs\default\Scripts\python.exe")

    def enable_debug_edge(self):
        """重启 Edge 并开调试端口, 之后自动下载可直接复用已登录会话"""
        import subprocess as sp
        bat = os.path.join(ROOT_DIR, "开启Edge调试模式.bat")
        if not os.path.exists(bat) and getattr(sys, "frozen", False):
            bat = os.path.join(APP_DIR, "开启Edge调试模式.bat")
        if not os.path.exists(bat):
            messagebox.showerror("缺失", bat)
            return
        if not messagebox.askyesno(
                "会关闭 Edge",
                "这个操作会关闭你所有 Edge 窗口，然后以调试模式重新打开\n"
                "（之后自动下载就不用再登录夸克了）。\n\n继续？"):
            return
        self.append_log("正在以调试模式重启 Edge…（完成后再点「自动网盘下载」）")
        try:
            sp.Popen(["cmd", "/c", "start", "", bat], shell=False)
        except Exception as e:
            self.append_log(f"启动失败: {e}")

    @staticmethod
    def debug_edge_up(port=9222):
        import urllib.request
        px = os.environ.get("NO_PROXY", "")
        if "127.0.0.1" not in px:
            os.environ["NO_PROXY"] = (px + "," if px else "") + "127.0.0.1,localhost"
            os.environ["no_proxy"] = os.environ["NO_PROXY"]
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version",
                                        timeout=3) as r:
                return json.loads(r.read().decode("utf-8", "ignore"))
        except Exception:
            return None

    def check_pwd(self, pwd):
        """开始前预检口令, 错了就早说, 别白跑 100 首"""
        import aac_engine
        try:
            c = aac_engine.AACClient()
            c.verify()
            ok, msg = c.login_pwd(pwd)
        except Exception as e:
            return True, f"预检异常: {e}"
        return ok, msg

    def find_py_with_selenium(self):
        if getattr(sys, "frozen", False):
            worker = os.path.join(APP_DIR, "MusicDownloaderWorker.exe")
            return worker if os.path.isfile(worker) else None
        for py in [self.VENV_PY, sys.executable]:
            if not py or not os.path.exists(py):
                continue
            try:
                import subprocess as sp
                r = sp.run([py, "-c", "import selenium"], capture_output=True, timeout=60)
                if r.returncode == 0:
                    return py
            except Exception:
                continue
        return None

    def count_pending_quark(self):
        """状态文件里还有多少条「有链接但没下载到文件」"""
        state_file = os.path.join(DATA_DIR, "aac_state.json")
        if not os.path.exists(state_file):
            return 0
        try:
            with open(state_file, encoding="utf-8") as f:
                state = json.load(f)
        except Exception:
            return 0
        return sum(1 for r in state.values() if r.get("quark"))

    def start_quark_dl(self):
        if getattr(self, "quark_running", False):
            messagebox.showinfo("进行中", "网盘下载已经在跑了，看日志。")
            return
        state_file = os.path.join(DATA_DIR, "aac_state.json")
        if not os.path.exists(state_file):
            messagebox.showwarning("还没有链接",
                                   "先点「开始下载」收集夸克网盘链接，\n再点「自动网盘下载」批量取回文件。")
            return
        with open(state_file, encoding="utf-8") as f:
            state = json.load(f)
        # 选中了若干行就只下载这几首(先试跑几首用)
        sel_keys = [self.iid_to_key(i) for i in self.tree.selection()]
        sel_keys = [k for k in sel_keys if k]
        # 不再跳过「已下载过」的条目, 每次都全部重取一遍
        todo = [(k, r["quark"]) for k, r in state.items()
                if r.get("quark") and (not sel_keys or k in sel_keys)]
        n = len(todo)
        if n == 0:
            messagebox.showinfo("没有待下载",
                                "选中的行还没有网盘链接，先跑一次"
                                "「开始下载」收集链接。")
            return
        if sel_keys:
            sub = {k: v for k, v in state.items() if k in sel_keys and v.get("quark")}
            state_file = os.path.join(DATA_DIR, "quark_batch_state.json")
            with open(state_file, "w", encoding="utf-8") as f:
                json.dump(sub, f, ensure_ascii=False, indent=1)

        py = self.find_py_with_selenium()
        if not py:
            if getattr(sys, "frozen", False):
                messagebox.showerror("文件缺失", "内置网盘下载组件缺失，请重新解压完整发布包。")
                return
            if not messagebox.askyesno(
                    "需要装依赖",
                    "自动网盘下载需要 selenium（约 2MB，装进隔离环境，不影响系统）。\n现在安装？"):
                return
            self.append_log("正在安装 selenium…")
            import subprocess as sp
            sp.run([sys.executable, "-m", "pip", "install", "--quiet", "selenium"],
                   timeout=300)
            py = self.find_py_with_selenium()
            if not py:
                messagebox.showerror("失败", "selenium 安装失败，看日志。")
                return

        out_dir = os.path.join(self.var_out.get() or DEFAULT_OUT, "网盘下载")
        cmd = [py, os.path.join(APP_DIR, "quark_browser_dl.py"),
               "--from-state", state_file, "--out-dir", out_dir]
        if getattr(sys, "frozen", False):
            cmd = [py, "--from-state", state_file, "--out-dir", out_dir]
        if self.debug_edge_up():
            self.append_log("检测到调试模式的 Edge → 接管你已登录的窗口, 无需再登录。")
        else:
            self.append_log("未检测到调试端口 → 用独立窗口, 首次需在窗口里登录一次夸克。")
            self.append_log("（想免登录: 先点「开启Edge调试(免登录)」再回来点这个按钮）")
        self.append_log("=" * 60)
        self.append_log(f"启动网盘自动下载: {n} 条待补, 浏览器窗口即将打开…")
        self.append_log("若提示未登录: 在弹出的浏览器里登录一次夸克即可, 之后全自动。")
        self.var_status.set(f"网盘下载中 0/{n}")

        self.quark_running = True
        self.quark_total = n
        self.quark_done = 0
        threading.Thread(target=self.quark_worker, args=(cmd,), daemon=True).start()

    def quark_worker(self, cmd):
        import subprocess as sp
        try:
            env = os.environ.copy()
            env["MUSICDL_ROOT"] = ROOT_DIR
            env["PYTHONIOENCODING"] = "utf-8"
            proc = sp.Popen(cmd, stdout=sp.PIPE, stderr=sp.STDOUT,
                            text=True, encoding="utf-8", errors="replace",
                            stdin=sp.DEVNULL, env=env,
                            creationflags=sp.CREATE_NO_WINDOW if os.name == "nt" else 0,
                            cwd=ROOT_DIR, bufsize=1)
            self.q.put(("qlog", ">>> 浏览器已启动"))
            for line in proc.stdout:
                line = line.rstrip()
                if line.startswith("@@DL\t"):
                    self.q.put(("qdl", line.split("\t")[1:]))
                else:
                    self.q.put(("qlog", line))
            if proc.wait() != 0:
                self.q.put(("qlog", f"网盘下载组件异常退出，退出码: {proc.returncode}"))
        except Exception as ex:
            self.q.put(("qlog", f"网盘下载进程出错: {ex}"))
        self.q.put(("qdone", None))

    # ---------- 结果表交互(双击/右键) ----------
    def iid_to_key(self, iid):
        for k, v in self.iid_map.items():
            if v == iid:
                return k
        return None

    def quark_url_for(self, key):
        state_file = os.path.join(DATA_DIR, "aac_state.json")
        if not key or not os.path.exists(state_file):
            return None
        try:
            with open(state_file, encoding="utf-8") as f:
                state = json.load(f)
        except Exception:
            return None
        return state.get(key, {}).get("quark")

    def selected_key(self, ev):
        iid = self.tree.identify_row(getattr(ev, "y", 0) or 0)
        if not iid:
            sel = self.tree.selection()
            iid = sel[0] if sel else None
        return iid, self.iid_to_key(iid) if iid else None

    def on_row_open_link(self, ev):
        _iid, key = self.selected_key(ev)
        url = self.quark_url_for(key)
        if url:
            self.append_log(f"打开网盘链接: {url}")
            webbrowser.open(url)
        else:
            self.append_log("这一行还没有网盘链接(需先跑一次下载收集)。")

    def on_row_menu(self, ev):
        iid, key = self.selected_key(ev)
        url = self.quark_url_for(key)
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="打开网盘链接", state="normal" if url else "disabled",
                      command=lambda: webbrowser.open(url) if url else None)
        m.add_command(label="复制链接", state="normal" if url else "disabled",
                      command=lambda: (self.root.clipboard_clear(),
                                       self.root.clipboard_append(url)) if url else None)
        m.add_command(label="复制 歌名 - 歌手",
                      command=lambda: (self.root.clipboard_clear(),
                                       self.root.clipboard_append(key or "")))
        m.tk_popup(ev.x_root, ev.y_root)

    def on_quark_result(self, url, status, msg):
        """回写结果表与状态文件"""
        state_file = os.path.join(DATA_DIR, "aac_state.json")
        try:
            with open(state_file, encoding="utf-8") as f:
                state = json.load(f)
        except Exception:
            state = {}
        for key, rec in state.items():
            if rec.get("quark") == url:
                rec["quark_dl"] = (msg if status == "OK" else f"失败:{msg}")
                iid = self.iid_map.get(key)
                if iid:
                    vals = list(self.tree.item(iid, "values"))
                    vals[4] = "网盘已下" if status == "OK" else "网盘失败"
                    self.tree.item(iid, values=vals,
                                   tags=("ok",) if status == "OK" else ("bad",))
                break
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=1)

    # ---------- 主线程泵 ----------
    def pump(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self.append_log(payload)
                elif kind == "prog":
                    done, total, title = payload
                    pct = 0 if not total else done * 100.0 / total
                    self.pb["value"] = pct
                    self.var_status.set(f"{done}/{total}  {str(title)[:18]}")
                elif kind == "rec":
                    key, rec, entry = payload
                    self.update_row(key, rec)
                elif kind == "qlog":
                    self.append_log(payload)
                elif kind == "qdl":
                    url, status, msg = payload
                    self.quark_done += 1
                    self.var_status.set(
                        f"网盘下载 {self.quark_done}/{self.quark_total}")
                    self.on_quark_result(url, status, msg)
                elif kind == "qdone":
                    self.quark_running = False
                    self.append_log("网盘下载流程结束。")
                    self.var_status.set("网盘下载结束")
                elif kind == "done":
                    self.finish(payload)
        except queue.Empty:
            pass
        self.root.after(120, self.pump)

    def append_log(self, msg):
        tag = None
        if isinstance(msg, str):
            low = msg
            if "失败" in low or "出错" in low or "无结果" in low:
                tag = "err"
            elif "置信度低" in low or "配额" in low or "已用尽" in low:
                tag = "warn"
        self.log.insert("end", str(msg) + "\n", tag)
        lines = int(self.log.index("end-1c").split(".")[0])
        if lines > LOG_MAX_LINES:
            self.log.delete("1.0", "600.0")
        self.log.see("end")

    def update_row(self, key, rec):
        iid = self.iid_map.get(key)
        if not iid:
            return
        m = rec.get("matched", {})
        mt = f'{m.get("title", "")} — {m.get("singer", "")}'.strip(" —")
        if rec.get("downloaded"):
            st, tag = "已下载", "ok"
        elif rec.get("quark"):
            st, tag = "网盘链接", "ok"
        elif rec.get("status") == "low_confidence":
            st, tag = "待确认", "warn"
        elif rec.get("status") == "no_search_result":
            st, tag = "无结果", "bad"
        else:
            st, tag = "未匹配", "bad"
        vals = list(self.tree.item(iid, "values"))
        vals[3], vals[4] = (mt or "—"), st
        self.tree.item(iid, values=vals, tags=(tag,))
        self.tree.see(iid)

    def finish(self, summary):
        self.running = False
        self.stop_flag = False
        self.btn_start.config(state="normal")
        self.btn_stop.config(state="disabled")
        self.pb["value"] = 100
        if summary.get("error"):
            self.var_status.set("出错了，看日志")
            return
        self.var_status.set(
            f"完成：直链 {summary.get('downloaded', 0)}/{summary.get('total', 0)}"
            f" · 网盘 {summary.get('matched', 0)}")
        self.append_log("=" * 60)
        self.append_log(f"输出目录: {summary.get('out_dir')}")
        # 自动续跑: 链接收集完成且用户没手动停止 -> 直接连上网盘下载
        if self.var_auto.get() and not self.user_stopped:
            pending = self.count_pending_quark()
            if pending > 0:
                self.append_log(f"自动续跑: {pending} 条网盘链接待取, "
                                f"稍后自动打开浏览器…(取消就点「停止」)")
                self.root.after(1500, self.start_quark_dl)
            else:
                self.append_log("没有待取的网盘链接, 不启动浏览器。")
        note = summary.get("quota_note")
        if note:
            self.append_log("直链情况: " + note)
            if summary.get("downloaded", 0) == 0:
                self.append_log("→ 一首都没走直链是这个原因, 不是程序坏了。"
                                " 解决办法: 填正确口令后重跑, 或等次日额度重置; "
                                "也可以直接用网盘链接把文件取回来。")
        # 收尾检查: 可疑项提示
        bad = []
        for iid in self.tree.get_children():
            v = self.tree.item(iid, "values")
            if v[4] in ("待确认", "未匹配", "无结果"):
                bad.append(v[1])
        if bad:
            self.append_log("需要人工复核: " + "、".join(bad[:20]))


def main():
    root = tk.Tk()
    try:
        root.iconbitmap(default="")  # 无图标时忽略
    except Exception:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        from packaging_check import run
        sys.exit(run(sys.modules[__name__], sys.argv[2]))
    main()
