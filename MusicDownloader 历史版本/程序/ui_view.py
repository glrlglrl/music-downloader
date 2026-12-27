"""Presentation layer for the music downloader; download logic stays in App."""
import tkinter as tk
from tkinter import ttk, scrolledtext

BG = "#F3F5FA"
INK = "#202B43"
MUTED = "#748097"
BLUE = "#3967E8"
LINE = "#E4E9F2"
WHITE = "#FFFFFF"


class ModernUI:
    def style_ui(self):
        self.root.configure(bg=BG)
        self.root.option_add("*Font", ("Microsoft YaHei UI", 10))
        self.root.option_add("*Menu.Font", ("Microsoft YaHei UI", 10))
        st = ttk.Style(self.root)
        st.theme_use("clam")
        st.configure(".", font=("Microsoft YaHei UI", 10), background=WHITE,
                     foreground=INK, bordercolor=LINE, lightcolor=LINE, darkcolor=LINE)
        st.configure("TFrame", background=WHITE)
        st.configure("Page.TFrame", background=BG)
        st.configure("TLabel", background=WHITE, foreground=INK)
        st.configure("Muted.TLabel", foreground=MUTED, font=("Microsoft YaHei UI", 9))
        st.configure("Title.TLabel", font=("Microsoft YaHei UI", 12, "bold"))
        st.configure("Field.TLabel", font=("Microsoft YaHei UI", 9, "bold"), foreground="#53617B")
        st.configure("TButton", padding=(12, 7), background=WHITE, borderwidth=1,
                     relief="flat", focusthickness=0)
        st.map("TButton", background=[("disabled", "#F4F6FA"), ("pressed", "#E4EBFF"),
                                      ("active", "#EEF3FF")],
               foreground=[("disabled", "#A2AABD"), ("active", BLUE)],
               bordercolor=[("focus", BLUE), ("active", "#C6D5FC")])
        st.configure("Accent.TButton", background=BLUE, foreground=WHITE,
                     bordercolor=BLUE, padding=(24, 9), font=("Microsoft YaHei UI", 10, "bold"))
        st.map("Accent.TButton", background=[("disabled", "#C8D3F1"), ("pressed", "#254CBA"),
                                             ("active", "#4D79F2")],
               foreground=[("disabled", "#F5F7FC"), ("!disabled", WHITE)],
               bordercolor=[("focus", "#173C9E"), ("!focus", BLUE)])
        st.configure("Quiet.TButton", borderwidth=0, foreground=MUTED, padding=(10, 5))
        st.configure("TEntry", padding=(9, 7), fieldbackground="#F8FAFD",
                     foreground=INK, insertcolor=INK, borderwidth=1)
        st.map("TEntry", bordercolor=[("focus", BLUE)])
        for kind in ("TCheckbutton", "TRadiobutton"):
            st.configure(kind, padding=(0, 3), background=WHITE, indicatorbackground=WHITE,
                         indicatorforeground=BLUE)
            st.map(kind, background=[("active", WHITE)],
                   indicatorbackground=[("selected", BLUE), ("!selected", WHITE)],
                   indicatorforeground=[("selected", WHITE)])
        st.configure("Treeview", rowheight=34, background=WHITE, fieldbackground=WHITE,
                     foreground=INK, borderwidth=0)
        st.configure("Treeview.Heading", background="#F5F7FC", foreground="#65718A",
                     font=("Microsoft YaHei UI", 9, "bold"), padding=(10, 9), relief="flat")
        st.map("Treeview", background=[("selected", "#E8EEFF")], foreground=[("selected", "#244BAE")])
        st.map("Treeview.Heading", background=[("active", "#EDF1FA")])
        st.configure("Horizontal.TProgressbar", troughcolor="#E6ECF7", background=BLUE,
                     bordercolor=BG, lightcolor=BLUE, darkcolor=BLUE, thickness=6)
        st.configure("TNotebook", background=WHITE, borderwidth=0, tabmargins=(0, 0, 0, 8))
        st.configure("TNotebook.Tab", padding=(18, 9), background=WHITE,
                     foreground=MUTED, borderwidth=0)
        st.map("TNotebook.Tab", background=[("selected", "#EDF2FF"), ("active", "#F5F7FC")],
               foreground=[("selected", BLUE)])
        st.configure("Vertical.TScrollbar", background="#D7DFEE", troughcolor=WHITE,
                     borderwidth=0, arrowsize=12)
        st.map("Vertical.TScrollbar", background=[("active", "#ADBBD4")])

        # A small code-drawn icon stays crisp and adds no image dependency.
        icon = tk.PhotoImage(width=32, height=32)
        icon.put(BLUE, to=(0, 0, 32, 32))
        for box in ((11, 8, 14, 24), (23, 6, 26, 22), (12, 6, 26, 10),
                    (6, 21, 14, 26), (18, 19, 26, 24)):
            icon.put(WHITE, to=box)
        self.app_icon = icon
        self.root.iconphoto(True, icon)

    @staticmethod
    def card(parent):
        return tk.Frame(parent, bg=WHITE, highlightbackground=LINE, highlightthickness=1,
                        padx=18, pady=15)

    @staticmethod
    def editor(parent, **kwargs):
        text = scrolledtext.ScrolledText(parent, bd=0, relief="flat", bg="#F8FAFD",
                   fg=INK, insertbackground=BLUE, selectbackground="#DDE7FF",
                   selectforeground=INK, padx=12, pady=10, highlightthickness=1,
                   highlightbackground=LINE, highlightcolor=BLUE,
                   font=("Microsoft YaHei UI", 10), spacing1=3, spacing3=3, **kwargs)
        text.vbar.configure(width=11, bd=0, relief="flat", background="#D7DFEE")
        return text

    def build_ui(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=3, minsize=372)
        self.root.rowconfigure(3, weight=2, minsize=176)

        header = tk.Frame(self.root, bg=BG)
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(18, 16))
        logo = tk.Canvas(header, width=46, height=46, bg=BG, highlightthickness=0)
        logo.pack(side="left", padx=(0, 12))
        logo.create_rectangle(1, 1, 45, 45, fill=BLUE, outline=BLUE)
        logo.create_line(19, 31, 19, 15, 34, 12, 34, 28, fill=WHITE, width=3)
        logo.create_oval(11, 27, 20, 34, fill=WHITE, outline=WHITE)
        logo.create_oval(26, 24, 35, 31, fill=WHITE, outline=WHITE)
        heading = tk.Frame(header, bg=BG)
        heading.pack(side="left")
        tk.Label(heading, text="音乐下载器", font=("Microsoft YaHei UI", 20, "bold"),
                 fg=INK, bg=BG).pack(anchor="w")
        tk.Label(heading, text="把喜欢的音乐，收进你的歌单。", fg=MUTED, bg=BG,
                 font=("Microsoft YaHei UI", 9)).pack(anchor="w")
        tk.Label(header, text="搜 索  /  匹 配  /  下 载", fg=MUTED, bg=BG,
                 font=("Microsoft YaHei UI", 9)).pack(side="right")

        content = ttk.Frame(self.root, style="Page.TFrame")
        content.grid(row=1, column=0, sticky="nsew", padx=24)
        content.rowconfigure(0, weight=1)
        content.columnconfigure(0, weight=1)
        content.columnconfigure(1, minsize=350)
        queue_card = self.card(content)
        queue_card.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        queue_card.columnconfigure(0, weight=1)
        queue_card.rowconfigure(3, weight=1)
        title_row = ttk.Frame(queue_card)
        title_row.grid(row=0, column=0, sticky="ew")
        ttk.Label(title_row, text="我的歌单", style="Title.TLabel").pack(side="left")
        self.var_count = tk.StringVar(value="共 0 首")
        tk.Label(title_row, textvariable=self.var_count, bg="#EDF2FF", fg=BLUE,
                 padx=10, pady=3, font=("Microsoft YaHei UI", 9)).pack(side="right")
        ttk.Label(queue_card, text="输入歌名或「歌名 - 歌手」，也可以在下方粘贴整份歌单。",
                  style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(5, 12))
        add_row = ttk.Frame(queue_card)
        add_row.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        self.var_one = tk.StringVar()
        self.song_entry = ttk.Entry(add_row, textvariable=self.var_one)
        self.song_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.song_entry.bind("<Return>", lambda _ev: self.add_one())
        ttk.Button(add_row, text="＋ 加入歌单", command=self.add_one).pack(side="right")
        self.txt = self.editor(queue_card, height=5, wrap="word", undo=True)
        self.txt.grid(row=3, column=0, sticky="nsew")
        self.txt.insert("1.0", self.cfg.get("last_list", ""))
        self.bind_menu(self.txt)
        # Modified covers paste, cut and undo as well as keyboard input.
        self.txt.bind("<<Modified>>", self.on_playlist_modified)
        bar = ttk.Frame(queue_card)
        bar.grid(row=4, column=0, sticky="ew", pady=(10, 0))
        ttk.Button(bar, text="导入歌单", command=self.load_file).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="保存歌单", command=self.save_file).pack(side="left")
        ttk.Button(bar, text="清空", style="Quiet.TButton", command=self.clear_list).pack(side="right")

        settings = self.card(content)
        settings.grid(row=0, column=1, sticky="nsew")
        ttk.Label(settings, text="下载设置", style="Title.TLabel").pack(anchor="w", pady=(0, 9))
        self.var_q = tk.StringVar(value=self.cfg.get("quality", "320"))
        self.var_mode = tk.StringVar(value="links" if self.cfg.get("links_only") else "direct")
        for caption, variable, choices in (
                ("音质", self.var_q, (("MP3 · 320k", "320"), ("FLAC · 无损", "flac"))),
                ("方式", self.var_mode, (("直链下载", "direct"), ("网盘链接", "links")))):
            row = ttk.Frame(settings)
            row.pack(fill="x", pady=(0, 5))
            ttk.Label(row, text=caption, style="Field.TLabel", width=5).pack(side="left")
            for label, value in choices:
                ttk.Radiobutton(row, text=label, variable=variable, value=value).pack(side="left", padx=(0, 12))
        ttk.Separator(settings).pack(fill="x", pady=(4, 10))
        ttk.Label(settings, text="下载口令（选填）", style="Field.TLabel").pack(anchor="w")
        self.var_pwd = tk.StringVar(value=self.cfg.get("pwd", "") or self.read_pwd_file())
        row = ttk.Frame(settings)
        row.pack(fill="x", pady=(5, 2))
        self.pwd_entry = ttk.Entry(row, textvariable=self.var_pwd, width=18, show="*")
        self.pwd_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.var_show = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="显示", variable=self.var_show, command=self.toggle_pwd).pack(side="right")
        self.var_remember = tk.BooleanVar(value=self.cfg.get("remember_pwd", False))
        ttk.Checkbutton(settings, text="记住口令", variable=self.var_remember).pack(anchor="w")
        ttk.Label(settings, text="直链有额度限制；网盘链接无需口令。", style="Muted.TLabel").pack(anchor="w", pady=(0, 9))
        ttk.Label(settings, text="保存位置", style="Field.TLabel").pack(anchor="w")
        row = ttk.Frame(settings)
        row.pack(fill="x", pady=(5, 7))
        self.var_out = tk.StringVar(value=self.cfg["out_dir"])
        ttk.Entry(row, textvariable=self.var_out, width=18).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(row, text="浏览", command=self.pick_dir).pack(side="right")
        self.var_auto = tk.BooleanVar(value=self.cfg.get("auto_quark", True))
        ttk.Checkbutton(settings, text="获取链接后自动下载网盘文件", variable=self.var_auto).pack(anchor="w")

        controls = ttk.Frame(self.root, style="Page.TFrame")
        controls.grid(row=2, column=0, sticky="ew", padx=24, pady=14)
        self.btn_start = ttk.Button(controls, text="开始下载", style="Accent.TButton", command=self.start)
        self.btn_start.pack(side="left")
        self.btn_stop = ttk.Button(controls, text="停止", command=self.stop, state="disabled")
        self.btn_stop.pack(side="left", padx=(8, 18))
        progress = ttk.Frame(controls, style="Page.TFrame")
        progress.pack(side="left", fill="x", expand=True)
        self.var_status = tk.StringVar(value="准备就绪，添加歌曲后即可开始")
        tk.Label(progress, textvariable=self.var_status, bg=BG, fg=MUTED,
                 anchor="w", font=("Microsoft YaHei UI", 9)).pack(fill="x", pady=(0, 5))
        self.pb = ttk.Progressbar(progress, mode="determinate", maximum=100)
        self.pb.pack(fill="x")
        ttk.Button(controls, text="打开下载目录", command=self.open_out).pack(side="right", padx=(20, 0))

        output = self.card(self.root)
        output.grid(row=3, column=0, sticky="nsew", padx=24)
        self.output_tabs = ttk.Notebook(output)
        self.output_tabs.pack(fill="both", expand=True)
        results = ttk.Frame(self.output_tabs)
        logs = ttk.Frame(self.output_tabs)
        self.output_tabs.add(results, text="下载结果")
        self.output_tabs.add(logs, text="运行日志")
        results.rowconfigure(0, weight=1)
        results.columnconfigure(0, weight=1)
        cols = ("no", "title", "artist", "matched", "status")
        self.tree = ttk.Treeview(results, columns=cols, show="headings", height=4, selectmode="extended")
        for name, label, width in zip(cols, ("序号", "歌曲", "歌手", "匹配结果", "状态"), (55, 200, 160, 350, 130)):
            self.tree.heading(name, text=label, anchor="w")
            self.tree.column(name, width=width, minwidth=45 if name == "no" else 80,
                             anchor="center" if name in ("no", "status") else "w", stretch=name != "no")
        self.tree.grid(row=0, column=0, sticky="nsew")
        vs = ttk.Scrollbar(results, orient="vertical", command=self.tree.yview)
        vs.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.bind("<Double-1>", self.on_row_open_link)
        self.tree.bind("<Button-3>", self.on_row_menu)
        self.tree.tag_configure("ok", foreground="#16816B", background="#F1FAF6")
        self.tree.tag_configure("warn", foreground="#A77519", background="#FFFBF0")
        self.tree.tag_configure("bad", foreground="#C14C57", background="#FFF3F3")
        self.log = self.editor(logs, height=4, wrap="word")
        self.log.pack(fill="both", expand=True)
        self.log.tag_config("warn", foreground="#A77519")
        self.log.tag_config("err", foreground="#C14C57")
        self.append_log("准备就绪。添加歌曲后点击「开始下载」，这里会显示任务进度。")

        footer = ttk.Frame(self.root, style="Page.TFrame")
        footer.grid(row=4, column=0, sticky="ew", padx=24, pady=(10, 14))
        for label, command in (("自动网盘下载", self.start_quark_dl),
                               ("Edge 免登录设置", self.enable_debug_edge),
                               ("网盘链接清单", self.open_report)):
            ttk.Button(footer, text=label, style="Quiet.TButton", command=command).pack(side="left", padx=(0, 8))
        tk.Label(footer, text="双击结果打开链接 · 右键复制", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 9)).pack(side="right")
        self.update_count()

    def on_playlist_modified(self, _event=None):
        if self.txt.edit_modified():
            self.update_count()
            self.txt.edit_modified(False)
