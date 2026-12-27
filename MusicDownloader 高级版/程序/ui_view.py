"""AURAL Studio presentation layer; the downloader logic lives in App."""
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
from dpi_support import configure_tk, window_dpi

BG = "#F5F6FA"
PAPER = "#FFFFFF"
WHITE = "#FFFFFF"
INK = "#202330"
TEXT = "#343846"
MUTED = "#8990A3"
GREEN = "#5B62D6"
GREEN_HOVER = "#4A51C4"
GREEN_SOFT = "#EEEFFF"
GOLD = "#5B62D6"
GOLD_SOFT = "#EEEFFF"
LINE = "#E8EAF0"
SIDEBAR = "#20212B"
SIDEBAR_MUTED = "#8D93A7"
FONT = "Microsoft YaHei UI"
PIXEL_OPTIONS = {
    "width", "height", "padx", "pady", "ipadx", "ipady", "minsize",
    "borderwidth", "highlightthickness", "selectborderwidth", "insertwidth",
}


class PillButton(tk.Canvas):
    """Flat rectangular button with crisp typography and hover feedback."""
    def __init__(self, parent, text, command=None, kind="secondary", width=120,
                 height=40, icon=None, font_size=10):
        self.kind = kind
        self.command = command
        self.enabled = True
        self.text = text
        self.icon = icon
        self.font_size = font_size
        colors = {
            "primary": (GREEN, WHITE),
            "secondary": (PAPER, INK),
            "soft": (GREEN_SOFT, GREEN),
            "gold": (GOLD_SOFT, "#806B46"),
            "dark": ("#303241", "#D5D8E9"),
            "nav": (SIDEBAR, SIDEBAR_MUTED),
            "nav_active": ("#34364B", "#BFC3FF"),
            "quiet": (BG, MUTED),
        }
        background, foreground = colors[kind]
        super().__init__(parent, width=width, height=height, bg=self.parent_bg(parent),
                         highlightthickness=0, cursor="hand2", bd=0)
        self.configure(width=width, height=height)
        self.base_bg, self.base_fg = background, foreground
        self.draw(background, foreground, self.winfo_reqwidth(), self.winfo_reqheight())
        self.bind("<Enter>", lambda _e: self.hover(True))
        self.bind("<Leave>", lambda _e: self.hover(False))
        self.bind("<ButtonRelease-1>", self.activate)
        self.bind("<Return>", self.activate)
        self.bind("<space>", self.activate)
        self.configure(takefocus=1)

    @staticmethod
    def parent_bg(parent):
        try:
            return parent.cget("background")
        except tk.TclError:
            return BG

    def draw(self, background, foreground, width, height):
        self.delete("all")
        outline = LINE if self.kind == "secondary" else background
        self.create_rectangle(1, 1, width-1, height-1, fill=background,
                              outline=outline, width=1)
        label = f"{self.icon}  {self.text}" if self.icon else self.text
        self.create_text(width / 2, height / 2 + 1, text=label,
                         font=(FONT, self.font_size, "bold" if self.kind == "primary" else "normal"),
                         fill=foreground)

    def hover(self, entering):
        if not self.enabled:
            return
        if self.kind == "primary":
            background = GREEN_HOVER if entering else self.base_bg
        elif self.kind in ("secondary", "soft"):
            background = GREEN_SOFT if entering else self.base_bg
        else:
            background = self.base_bg
        self.draw(background, self.base_fg, self.winfo_reqwidth(), self.winfo_reqheight())

    def activate(self, _event=None):
        if self.enabled and self.command:
            self.command()
        return "break"

    def configure(self, cnf=None, **kw):
        state = kw.pop("state", None) if kw else None
        if state is not None:
            self.enabled = state == tk.NORMAL
            self.configure(cursor="hand2" if self.enabled else "arrow")
            foreground = self.base_fg if self.enabled else "#A6ADA6"
            background = self.base_bg if self.enabled else "#E9EBE5"
            self.draw(background, foreground, self.winfo_reqwidth(), self.winfo_reqheight())
        return super().configure(cnf, **kw)

    config = configure


class ModernUI:
    @staticmethod
    def _scale(value):
        return value * ModernUI.ui_scale

    @classmethod
    def _scaled(cls, value):
        if isinstance(value, int):
            return cls._scale(value)
        if isinstance(value, (tuple, list)):
            return tuple(cls._scaled(item) for item in value)
        return value

    def _scale_dimensions(self):
        """Scale pixel geometry while leaving point-sized, native-rendered fonts alone."""
        ModernUI.ui_scale = self.ui_scale
        for cls in (tk.Wm, tk.Misc):
            for name in ("configure", "config"):
                original = getattr(cls, name, None)
                if original is None:
                    continue
                def convert(self, cnf=None, _original=original, **kwargs):
                    for key, value in kwargs.items():
                        if key in PIXEL_OPTIONS:
                            kwargs[key] = ModernUI._scaled(value)
                    return _original(self, cnf, **kwargs)
                setattr(cls, name, convert)

    def style_ui(self):
        # Real DPI, not Windows' virtualized 96-DPI coordinate space.
        self.dpi = configure_tk(self.root)
        self.ui_scale = self.dpi / 96.0
        self._scale_dimensions()
        self.root.configure(bg=BG)
        self.root.option_add("*Font", (FONT, 10))
        self.root.option_add("*Menu.Font", (FONT, 10))
        self.root.option_add("*Menu.Background", PAPER)
        self.root.option_add("*Menu.Foreground", TEXT)
        self.root.option_add("*Menu.ActiveBackground", GREEN_SOFT)
        self.root.option_add("*Menu.ActiveForeground", GREEN)
        st = ttk.Style(self.root)
        st.theme_use("clam")
        st.configure(".", font=(FONT, 10), background=PAPER, foreground=TEXT,
                     bordercolor=LINE, lightcolor=LINE, darkcolor=LINE)
        st.configure("TFrame", background=PAPER)
        st.configure("Page.TFrame", background=BG)
        st.configure("TLabel", background=PAPER, foreground=TEXT)
        st.configure("Muted.TLabel", foreground=MUTED, font=(FONT, 9))
        st.configure("Title.TLabel", font=(FONT, 12, "bold"), foreground=INK)
        st.configure("Field.TLabel", font=(FONT, 9, "bold"), foreground="#656C80")
        st.configure("TButton", padding=(12, 7), background=PAPER, borderwidth=1,
                     relief="flat", focusthickness=0)
        st.map("TButton", background=[("pressed", GREEN_SOFT), ("active", GREEN_SOFT)],
               foreground=[("active", GREEN)], bordercolor=[("focus", GREEN)])
        st.configure("Accent.TButton", background=GREEN, foreground=WHITE,
                     bordercolor=GREEN, padding=(24, 9), font=(FONT, 10, "bold"))
        st.map("Accent.TButton", background=[("disabled", "#D2DAD4"), ("active", GREEN_HOVER)],
               foreground=[("!disabled", WHITE)])
        st.configure("Quiet.TButton", borderwidth=0, foreground=MUTED, padding=(10, 5))
        st.configure("TEntry", padding=(10, 8), fieldbackground="#F7F8FC",
                     foreground=TEXT, insertcolor=GREEN, borderwidth=1)
        st.map("TEntry", bordercolor=[("focus", GOLD)])
        for kind in ("TCheckbutton", "TRadiobutton"):
            st.configure(kind, padding=(0, 3), background=PAPER, indicatorbackground=PAPER,
                         indicatorforeground=GREEN)
            st.map(kind, background=[("active", PAPER)],
                   indicatorbackground=[("selected", GREEN), ("!selected", PAPER)],
                   indicatorforeground=[("selected", WHITE)])
        st.configure("Treeview", rowheight=36, background=PAPER, fieldbackground=PAPER,
                     foreground=TEXT, borderwidth=0, font=(FONT, 9))
        st.configure("Treeview.Heading", background="#F3F4F8", foreground=MUTED,
                     font=(FONT, 9, "bold"), padding=(10, 9), relief="flat", borderwidth=0)
        st.map("Treeview", background=[("selected", GREEN_SOFT)],
               foreground=[("selected", GREEN)])
        st.map("Treeview.Heading", background=[("active", "#E8EAF3")])
        st.configure("Horizontal.TProgressbar", troughcolor="#E8EAF3", background=GOLD,
                     bordercolor=BG, lightcolor=GOLD, darkcolor=GOLD, thickness=4)
        st.configure("TNotebook", background=PAPER, borderwidth=0, tabmargins=(0, 0, 0, 8))
        st.configure("TNotebook.Tab", padding=(20, 9), background=PAPER,
                     foreground=MUTED, borderwidth=0)
        st.map("TNotebook.Tab", background=[("selected", GREEN_SOFT), ("active", "#F3F4F8")],
               foreground=[("selected", GREEN)])
        st.configure("Vertical.TScrollbar", background="#D7DBE8", troughcolor=PAPER,
                     borderwidth=0, arrowsize=11)
        st.map("Vertical.TScrollbar", background=[("active", "#B0B7D0")])
        self.make_icon()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.bind("<<DpiChanged>>", self.on_dpi_changed, add="+")

    def on_dpi_changed(self, _event=None):
        """Tk handles the suggested window bounds; refresh its native font scale."""
        dpi = window_dpi(self.root)
        if dpi != self.dpi:
            self.dpi = dpi
            self.root.tk.call("tk", "scaling", dpi / 72.0)

    def make_icon(self):
        from PIL import Image, ImageDraw, ImageTk
        # A vector-built 256px source stays crisp at both app-icon and titlebar sizes.
        image = Image.new("RGBA", (256, 256), GREEN)
        draw = ImageDraw.Draw(image)
        for x, top, bottom in ((68, 110, 156), (94, 76, 190), (120, 52, 214),
                               (146, 84, 182), (172, 106, 160)):
            draw.rectangle((x, top, x + 12, bottom), fill=WHITE)
        self.app_icon = ImageTk.PhotoImage(image)
        self.root.iconphoto(True, self.app_icon)

    @staticmethod
    def card(parent):
        return tk.Frame(parent, bg=PAPER, highlightbackground=LINE, highlightthickness=1,
                        padx=24, pady=20)

    @staticmethod
    def editor(parent, **kwargs):
        text = scrolledtext.ScrolledText(parent, bd=0, relief="flat", bg="#F7F8FC",
                    fg=TEXT, insertbackground=GREEN, selectbackground="#DFE1FF",
                    selectforeground=TEXT, padx=13, pady=12, highlightthickness=1,
                    highlightbackground=LINE, highlightcolor=GOLD,
                    font=(FONT, 10), spacing1=3, spacing3=3, **kwargs)
        text.vbar.configure(width=10, bd=0, relief="flat", background="#D7DBE8")
        return text

    def label(self, parent, text, size=10, color=TEXT, bold=False, **kwargs):
        return tk.Label(parent, text=text, font=(FONT, size, "bold" if bold else "normal"),
                        fg=color, bg=parent.cget("bg"), **kwargs)

    def build_ui(self):
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)
        self.build_sidebar()
        main = tk.Frame(self.root, bg=BG)
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=3, minsize=440)
        main.rowconfigure(3, weight=2, minsize=205)
        self.build_header(main)
        self.build_workspace(main)
        self.build_output(main)
        self.build_footer(main)
        self.update_count()
        self.refresh_summary()

    def build_sidebar(self):
        side = tk.Frame(self.root, bg=SIDEBAR, width=220)
        side.grid(row=0, column=0, sticky="ns")
        side.grid_propagate(False)
        brand = tk.Frame(side, bg=SIDEBAR)
        brand.pack(fill="x", padx=27, pady=(34, 48))
        mark = tk.Canvas(brand, width=34, height=34, bg=SIDEBAR, highlightthickness=0)
        mark.pack(anchor="w", pady=(0, 15))
        for x, y, h in ((2, 12, 9), (9, 7, 19), (16, 2, 29), (23, 9, 15)):
            mark.create_rectangle(x, y, x + 3, y + h, fill="#BFC3FF", outline="")
        self.label(brand, "A U R A L", 20, WHITE, True).pack(anchor="w")
        self.label(brand, "音律 · 私人音乐工坊", 10, "#C6CAD8").pack(anchor="w", pady=(5, 0))
        self.label(brand, "YOUR SOUND, YOUR COLLECTION", 7, SIDEBAR_MUTED).pack(anchor="w", pady=(5, 0))
        self.label(side, "工 作 空 间", 8, SIDEBAR_MUTED).pack(anchor="w", padx=28, pady=(0, 12))
        PillButton(side, "音乐工作台", self.show_workspace, "nav_active", 168, 43, "⌂").pack(padx=26, anchor="w")
        PillButton(side, "下载结果", self.show_results, "nav", 168, 43, "≡").pack(padx=26, pady=(5, 0), anchor="w")
        PillButton(side, "网盘工具", self.show_quark_tools, "nav", 168, 43, "↗").pack(padx=26, pady=(5, 0), anchor="w")
        note = tk.Frame(side, bg=SIDEBAR)
        note.pack(side="bottom", fill="x", padx=27, pady=28)
        self.label(note, "S I M P L E   S T E P S", 8, "#BFC3FF").pack(anchor="w", pady=(0, 12))
        for number, title in (("01", "写下心动旋律"), ("02", "匹配理想音质"), ("03", "留存专属珍藏")):
            row = tk.Frame(note, bg=SIDEBAR)
            row.pack(fill="x", pady=5)
            self.label(row, number, 9, "#7F87A3").pack(side="left", padx=(0, 12))
            self.label(row, title, 9, "#BFC5D5").pack(side="left")
        self.label(note, "LOCAL WORKSPACE  /  V2.0", 7, "#6F768D").pack(anchor="w", pady=(23, 0))

    def build_header(self, main):
        header = tk.Frame(main, bg=BG)
        header.grid(row=0, column=0, sticky="ew", padx=32, pady=(26, 19))
        header.columnconfigure(0, weight=1)
        left = tk.Frame(header, bg=BG)
        left.grid(row=0, column=0, sticky="w")
        self.label(left, "让好音乐，成为收藏。", 24, INK, True).pack(anchor="w")
        self.label(left, "搜索 · 匹配 · 下载，把每一份心动留在身边。", 10, MUTED).pack(anchor="w", pady=(8, 0))
        tools = tk.Frame(header, bg=BG)
        tools.grid(row=0, column=1, sticky="e")
        self.label(tools, "●  就绪", 9, GREEN).pack(side="left", padx=(0, 16))
        PillButton(tools, "打开收藏夹", self.open_out, "secondary", 130, 38, "↗").pack(side="left")

    def build_workspace(self, main):
        content = tk.Frame(main, bg=BG)
        content.grid(row=2, column=0, sticky="nsew", padx=32, pady=(0, 18))
        content.rowconfigure(0, weight=1)
        content.columnconfigure(0, weight=5, minsize=450)
        content.columnconfigure(1, weight=4, minsize=375)
        queue_card = self.card(content)
        queue_card.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        queue_card.columnconfigure(0, weight=1)
        queue_card.rowconfigure(4, weight=1)
        title_row = tk.Frame(queue_card, bg=PAPER)
        title_row.grid(row=0, column=0, sticky="ew")
        self.label(title_row, "音乐队列", 13, INK, True).pack(side="left")
        self.var_count = tk.StringVar(value="0 首歌曲")
        count = tk.Label(title_row, textvariable=self.var_count, bg=GOLD_SOFT, fg=GREEN,
                         padx=10, pady=3, font=(FONT, 8))
        count.pack(side="right")
        self.label(queue_card, "每行一首，使用「歌名 - 歌手」可获得更准确的匹配。",
                   9, MUTED).grid(row=1, column=0, sticky="w", pady=(7, 14))
        add_row = tk.Frame(queue_card, bg=PAPER)
        add_row.grid(row=2, column=0, sticky="ew")
        add_row.columnconfigure(0, weight=1)
        self.var_one = tk.StringVar()
        self.song_entry = ttk.Entry(add_row, textvariable=self.var_one)
        self.song_entry.grid(row=0, column=0, sticky="ew", padx=(0, 9))
        self.song_entry.bind("<Return>", lambda _ev: self.add_one())
        PillButton(add_row, "加入队列", self.add_one, "soft", 100, 35, "+").grid(row=0, column=1)
        self.label(queue_card, "也可以将整份歌单粘贴到下方", 8, MUTED).grid(row=3, column=0, sticky="w", pady=(8, 5))
        self.txt = self.editor(queue_card, height=5, wrap="word", undo=True)
        self.txt.grid(row=4, column=0, sticky="nsew")
        self.txt.insert("1.0", self.cfg.get("last_list", ""))
        self.bind_menu(self.txt)
        self.txt.bind("<<Modified>>", self.on_playlist_modified)
        self.txt.bind("<Control-Return>", lambda _e: self.start())
        self.playlist_hint = tk.Label(self.txt, text="例如：\n周杰伦 - 晴天\nTaylor Swift - Lover",
                                      justify="left", bg="#F7F8FC", fg="#9CA3B5", font=(FONT, 10))
        self.txt.bind("<FocusIn>", lambda _e: self.refresh_playlist_hint())
        self.txt.bind("<KeyRelease>", lambda _e: self.refresh_playlist_hint(), add="+")
        self.txt.bind("<<Paste>>", lambda _e: self.root.after_idle(self.refresh_playlist_hint), add="+")
        self.refresh_playlist_hint()
        bar = tk.Frame(queue_card, bg=PAPER)
        bar.grid(row=5, column=0, sticky="ew", pady=(13, 0))
        PillButton(bar, "导入歌单", self.load_file, "secondary", 92, 32).pack(side="left")
        PillButton(bar, "保存歌单", self.save_file, "secondary", 92, 32).pack(side="left", padx=8)
        PillButton(bar, "清空", self.clear_list, "quiet", 56, 32).pack(side="right")
        self.build_settings(content)

    def build_settings(self, content):
        settings = self.card(content)
        settings.grid(row=0, column=1, sticky="nsew")
        self.label(settings, "下载偏好", 13, INK, True).pack(anchor="w")
        self.label(settings, "为你的收藏，选择合适的打开方式。", 9, MUTED).pack(anchor="w", pady=(5, 10))
        self.var_q = tk.StringVar(value=self.cfg.get("quality", "320"))
        self.var_mode = tk.StringVar(value="links" if self.cfg.get("links_only") else "direct")
        preferences = tk.Frame(settings, bg=PAPER)
        preferences.pack(fill="x")
        for row_index, caption, variable, choices in (
                (0, "音质", self.var_q, (("320k MP3", "320"), ("FLAC 无损", "flac"))),
                (1, "获取方式", self.var_mode, (("直链下载", "direct"), ("网盘链接", "links")))):
            group = tk.Frame(preferences, bg=PAPER)
            group.grid(row=row_index, column=0, sticky="ew", pady=(0, 1))
            self.label(group, caption, 9, "#656C80", True, width=7, anchor="w").pack(side="left")
            for label, value in choices:
                ttk.Radiobutton(group, text=label, variable=variable, value=value).pack(side="left", padx=(0, 16))
        preferences.columnconfigure(0, weight=1)
        self.var_auto = tk.BooleanVar(value=self.cfg.get("auto_quark", True))
        ttk.Checkbutton(settings, text="获取网盘链接后，自动取回文件", variable=self.var_auto).pack(anchor="w", pady=(3, 7))
        tk.Frame(settings, height=1, bg=LINE).pack(fill="x", pady=(2, 9))
        self.label(settings, "保存位置", 9, "#656C80", True).pack(anchor="w")
        row = tk.Frame(settings, bg=PAPER)
        row.pack(fill="x", pady=(5, 9))
        row.columnconfigure(0, weight=1)
        self.var_out = tk.StringVar(value=self.cfg["out_dir"])
        ttk.Entry(row, textvariable=self.var_out).grid(row=0, column=0, sticky="ew", padx=(0, 7))
        PillButton(row, "浏览", self.pick_dir, "secondary", 66, 35).grid(row=0, column=1)
        self.label(settings, "下载口令（选填）", 9, "#656C80", True).pack(anchor="w")
        row = tk.Frame(settings, bg=PAPER)
        row.pack(fill="x", pady=(5, 0))
        row.columnconfigure(0, weight=1)
        self.var_pwd = tk.StringVar(value=self.cfg.get("pwd", "") or self.read_pwd_file())
        self.pwd_entry = ttk.Entry(row, textvariable=self.var_pwd, show="•")
        self.pwd_entry.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.var_show = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="显示", variable=self.var_show, command=self.toggle_pwd).grid(row=0, column=1)
        self.var_remember = tk.BooleanVar(value=self.cfg.get("remember_pwd", False))
        ttk.Checkbutton(settings, text="记住口令", variable=self.var_remember).pack(anchor="w")
        self.label(settings, "直链受站点额度限制，网盘链接无需口令。", 8, MUTED).pack(anchor="w", pady=(0, 12))
        self.download_controls = tk.Frame(settings, bg=PAPER)
        self.download_controls.pack(side="bottom", fill="x")
        self.btn_start = PillButton(self.download_controls, "开启音乐收藏", self.start, "primary", 172, 43, "▷")
        self.btn_start.pack(side="left")
        self.btn_stop = PillButton(self.download_controls, "停止", self.stop, "secondary", 74, 43)
        self.btn_stop.pack(side="left", padx=(9, 0))
        self.btn_stop.configure(state="disabled")

    def build_output(self, main):
        output = self.card(main)
        output.grid(row=3, column=0, sticky="nsew", padx=32)
        heading = tk.Frame(output, bg=PAPER)
        heading.pack(fill="x", pady=(0, 10))
        self.label(heading, "任务动态", 12, INK, True).pack(side="left")
        self.var_status = tk.StringVar(value="准备就绪，等待你的第一份歌单")
        self.label(heading, "", 8, MUTED).pack(side="left", padx=10)
        tk.Label(heading, textvariable=self.var_status, bg=PAPER, fg=MUTED,
                 font=(FONT, 8)).pack(side="left")
        PillButton(heading, "自动网盘下载", self.start_quark_dl, "soft", 124, 31).pack(side="right")
        self.pb = ttk.Progressbar(output, mode="determinate", maximum=100)
        self.pb.pack(fill="x", pady=(0, 12))
        self.output_tabs = ttk.Notebook(output)
        self.output_tabs.pack(fill="both", expand=True)
        results = ttk.Frame(self.output_tabs)
        logs = ttk.Frame(self.output_tabs)
        self.output_tabs.add(results, text="  下载结果  ")
        self.output_tabs.add(logs, text="  运行日志  ")
        results.rowconfigure(0, weight=1)
        results.columnconfigure(0, weight=1)
        cols = ("no", "title", "artist", "matched", "status")
        self.tree = ttk.Treeview(results, columns=cols, show="headings", height=4, selectmode="extended")
        for name, label, width in zip(cols, ("编号", "歌曲", "歌手", "匹配结果", "状态"),
                                     (54, 190, 145, 330, 105)):
            self.tree.heading(name, text=label, anchor="w")
            self.tree.column(name, width=width, minwidth=45 if name == "no" else 80,
                             anchor="center" if name in ("no", "status") else "w", stretch=name != "no")
        self.tree.grid(row=0, column=0, sticky="nsew")
        vs = ttk.Scrollbar(results, orient="vertical", command=self.tree.yview)
        vs.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.bind("<Double-1>", self.on_row_open_link)
        self.tree.bind("<Button-3>", self.on_row_menu)
        self.tree.tag_configure("ok", foreground="#36866B", background="#F0F8F5")
        self.tree.tag_configure("warn", foreground="#A37D3E", background="#FCF8F0")
        self.tree.tag_configure("bad", foreground="#BC6160", background="#FCF2F2")
        self.empty_state = tk.Frame(results, bg=PAPER)
        self.empty_state.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.label(self.empty_state, "♪", 30, "#C9CDDD").pack(pady=(16, 5))
        self.label(self.empty_state, "你的下一首心动，将在这里出现", 10, "#737B8D").pack()
        self.label(self.empty_state, "添加歌曲并开始下载，即可查看匹配结果与进度", 8, MUTED).pack(pady=(6, 20))
        self.log = self.editor(logs, height=4, wrap="word")
        self.log.pack(fill="both", expand=True)
        self.log.tag_config("warn", foreground="#A37D3E")
        self.log.tag_config("err", foreground="#BC6160")
        self.append_log("准备就绪。添加歌曲后点击「开启音乐收藏」，这里会显示任务进度。")

    def build_footer(self, main):
        footer = tk.Frame(main, bg=BG)
        footer.grid(row=4, column=0, sticky="ew", padx=32, pady=(10, 18))
        self.label(footer, "AURAL STUDIO  /  让音乐常伴左右", 8, MUTED).pack(side="left")
        for text, command in (("使用指南", self.show_help), ("Edge 免登录", self.enable_debug_edge),
                              ("链接清单", self.open_report)):
            PillButton(footer, text, command, "quiet", 86, 29).pack(side="right", padx=(6, 0))

    def refresh_playlist_hint(self):
        if self.get_text().strip() or self.txt.focus_get() == self.txt:
            self.playlist_hint.place_forget()
        else:
            self.playlist_hint.place(x=15, y=10)

    def refresh_summary(self):
        if hasattr(self, "var_count"):
            count = len([x for x in self.get_text().splitlines() if x.strip() and not x.strip().startswith("#")])
            self.var_count.set(f"{count} 首歌曲")

    def refresh_empty_state(self):
        if self.tree.get_children():
            self.empty_state.place_forget()
        else:
            self.empty_state.place(relx=0, rely=0, relwidth=1, relheight=1)

    def show_workspace(self):
        self.song_entry.focus_set()

    def show_results(self):
        self.output_tabs.select(0)

    def show_quark_tools(self):
        messagebox.showinfo("网盘工具", "先通过音乐队列收集夸克网盘链接，再点击「自动网盘下载」取回文件。\n\n"
                            "选中结果表中的若干行，可以只下载所选歌曲。\n"
                            "使用「Edge 免登录」可复用浏览器登录状态；操作前请保存浏览器中的工作。")

    def show_help(self):
        messagebox.showinfo("AURAL 使用指南", "1. 输入「歌名 - 歌手」，回车加入队列；也可批量粘贴或导入歌单。\n\n"
                            "2. 选择音质和获取方式，点击「开启音乐收藏」。\n\n"
                            "3. 直链有站点额度限制；网盘链接无需口令，可通过浏览器自动取回。\n\n"
                            "提示：匹配结果建议人工复核；双击结果打开网盘链接，右键可复制。\n"
                            "快捷键：Enter 添加歌曲，Ctrl + Enter 开始下载。")

    def on_playlist_modified(self, _event=None):
        if self.txt.edit_modified():
            self.refresh_summary()
            self.refresh_playlist_hint()
            self.txt.edit_modified(False)

    def on_close(self):
        if self.running or self.quark_running:
            if not messagebox.askyesno("任务进行中", "仍有下载任务正在进行，确定退出吗？"):
                return
        if hasattr(self, "txt"):
            self.cfg.update({
                "last_list": self.get_text(),
                "out_dir": self.var_out.get(),
                "quality": self.var_q.get(),
                "links_only": self.var_mode.get() == "links",
                "auto_quark": self.var_auto.get(),
                "remember_pwd": self.var_remember.get(),
                "pwd": self.var_pwd.get() if self.var_remember.get() else "",
            })
            self.save_config()
        self.root.destroy()
