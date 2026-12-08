import ctypes
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from .models import AssemblyOutput, TraceSnapshot
from .one_pass_engine import OnePassAssembler
from .trace_reporter import TraceReporter

BG_WINDOW = "#E4E8EE"
BG_TOPBAR = "#DCD4EA"
BG_STEPBAR = "#DAE4EE"
BG_PANEL = "#EDEAF5"
BG_TAB_IDLE = "#D5CAE6"
BG_HEADING = "#CFC2E2"

BG_TABLE = "#FFFFFF"
BG_ROW_ALT = "#F6F4FB"

FG_TEXT = "#1D1B2B"
FG_MUTED = "#555268"

ACCENT_PLUM = "#5F467E"
ACCENT_SLATE = "#4F6B82"
ACCENT_SLATE_DARK = "#3E566A"
STATUS_OK = "#1E6B52"
STATUS_WARN = "#8A5311"
STATUS_ERR = "#A12638"
BORDER_LINE = "#C2CBE0"


def _enable_dpi() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


class AssemblerGUI:
    def __init__(self, root: tk.Tk, initial_file: Optional[Path] = None) -> None:
        self.root = root
        self.root.title("One-Pass SIC/XE Assembler")
        self.root.geometry("1420x860")
        self.root.minsize(1060, 660)
        self.root.configure(bg=BG_WINDOW)

        self.current_file: Optional[Path] = initial_file
        self.output: Optional[AssemblyOutput] = None
        self.source_text: str = ""
        self.current_step_idx: int = 0
        self.is_playing: bool = False
        self._play_after_id: Optional[str] = None
        self._updating_slider: bool = False
        self._show_raw_obj: tk.BooleanVar = tk.BooleanVar(value=False)
        self._editor_win: Optional[tk.Toplevel] = None
        self._editor_box: Optional[tk.Text] = None

        self._configure_styles()
        self._build_ui()
        self._bind_shortcuts()

        if initial_file is not None and initial_file.exists():
            self.load_file(initial_file)
        else:
            default_testfw = Path.cwd() / "TESTFW.txt"
            if default_testfw.exists():
                self.load_file(default_testfw)

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")

        style.configure(".", background=BG_WINDOW, foreground=FG_TEXT, font=("Segoe UI", 10))
        style.configure("Window.TFrame", background=BG_WINDOW)
        style.configure("Topbar.TFrame", background=BG_TOPBAR)
        style.configure("Stepbar.TFrame", background=BG_STEPBAR)
        style.configure("Panel.TFrame", background=BG_PANEL)

        style.configure("AppTitle.TLabel", background=BG_TOPBAR, foreground=ACCENT_PLUM, font=("Segoe UI Semibold", 14))
        style.configure("Summary.TLabel", background=BG_TOPBAR, foreground=FG_TEXT, font=("Consolas", 10, "bold"))
        style.configure("FileSub.TLabel", background=BG_TOPBAR, foreground=FG_MUTED, font=("Segoe UI", 9))

        style.configure("StepCount.TLabel", background=BG_STEPBAR, foreground=ACCENT_PLUM, font=("Segoe UI Semibold", 11))
        style.configure("ActiveStmt.TLabel", background=BG_STEPBAR, foreground=FG_TEXT, font=("Consolas", 11, "bold"))
        style.configure("ActiveMeta.TLabel", background=BG_STEPBAR, foreground=ACCENT_SLATE_DARK, font=("Consolas", 10, "bold"))

        style.configure("Section.TLabel", background=BG_PANEL, foreground=ACCENT_PLUM, font=("Segoe UI Semibold", 11))
        style.configure("SubNote.TLabel", background=BG_PANEL, foreground=FG_MUTED, font=("Segoe UI", 9))
        style.configure("PanelCheck.TCheckbutton", background=BG_PANEL, foreground=FG_TEXT, font=("Segoe UI", 10))

        style.configure(
            "Secondary.TButton",
            background=BG_TAB_IDLE,
            foreground=FG_TEXT,
            bordercolor="#B6A7CC",
            focusthickness=0,
            padding=(12, 6),
            font=("Segoe UI Semibold", 10),
        )
        style.map(
            "Secondary.TButton",
            background=[("active", "#C5B7DC"), ("pressed", ACCENT_PLUM)],
            foreground=[("pressed", "#FFFFFF")],
        )

        style.configure(
            "Primary.TButton",
            background=ACCENT_SLATE,
            foreground="#FFFFFF",
            bordercolor=ACCENT_SLATE_DARK,
            focusthickness=0,
            padding=(14, 6),
            font=("Segoe UI Semibold", 10),
        )
        style.map("Primary.TButton", background=[("active", ACCENT_SLATE_DARK), ("pressed", ACCENT_PLUM)])

        style.configure("TNotebook", background=BG_WINDOW, borderwidth=0, tabmargins=(0, 0, 0, 4))
        style.configure(
            "TNotebook.Tab",
            background=BG_TAB_IDLE,
            foreground=FG_TEXT,
            padding=(16, 8),
            font=("Segoe UI Semibold", 10),
            borderwidth=0,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", ACCENT_PLUM), ("active", "#C4B5DB")],
            foreground=[("selected", "#FFFFFF"), ("active", FG_TEXT)],
        )

        # Spacious, high-contrast tables
        style.configure(
            "Treeview",
            background=BG_TABLE,
            fieldbackground=BG_TABLE,
            foreground=FG_TEXT,
            rowheight=30,
            borderwidth=1,
            bordercolor=BORDER_LINE,
            font=("Consolas", 10),
        )
        style.configure(
            "Treeview.Heading",
            background=BG_HEADING,
            foreground=FG_TEXT,
            relief="flat",
            padding=(8, 7),
            font=("Segoe UI Semibold", 10),
        )
        style.map("Treeview", background=[("selected", ACCENT_SLATE)], foreground=[("selected", "#FFFFFF")])
        style.map("Treeview.Heading", background=[("active", "#C1B1D7")])
        style.configure("Horizontal.TScale", background=BG_STEPBAR, troughcolor=BG_TABLE)

    def _build_ui(self) -> None:
        # 1. Slim Top Header Bar: Title + Program Stats + File Actions
        topbar = ttk.Frame(self.root, style="Topbar.TFrame", padding=(18, 10))
        topbar.pack(fill=tk.X)

        left_title = ttk.Frame(topbar, style="Topbar.TFrame")
        left_title.pack(side=tk.LEFT)
        ttk.Label(left_title, text="One-Pass SIC/XE Assembler", style="AppTitle.TLabel").pack(anchor=tk.W)
        self.summary_var = tk.StringVar(value="No file loaded")
        ttk.Label(left_title, textvariable=self.summary_var, style="Summary.TLabel").pack(anchor=tk.W, pady=(2, 0))

        right_btns = ttk.Frame(topbar, style="Topbar.TFrame")
        right_btns.pack(side=tk.RIGHT)
        ttk.Button(right_btns, text="Open File...", style="Primary.TButton", command=self.prompt_open_file).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Button(right_btns, text="Edit Source...", style="Secondary.TButton", command=self.open_source_editor).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Button(right_btns, text="Re-Assemble", style="Secondary.TButton", command=self.run_assembly).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Button(right_btns, text="Export Files...", style="Secondary.TButton", command=self.prompt_save_outputs).pack(
            side=tk.LEFT, padx=4
        )

        # 2. Dedicated Step Navigation & Current Statement Highlight Bar
        stepbar = ttk.Frame(self.root, style="Stepbar.TFrame", padding=(18, 10))
        stepbar.pack(fill=tk.X, padx=14, pady=(10, 8))

        nav_row = ttk.Frame(stepbar, style="Stepbar.TFrame")
        nav_row.pack(fill=tk.X)

        ttk.Button(nav_row, text="First", style="Secondary.TButton", command=self.step_first).pack(side=tk.LEFT, padx=2)
        ttk.Button(nav_row, text="< Prev", style="Secondary.TButton", command=self.step_prev).pack(side=tk.LEFT, padx=2)
        self.play_btn_var = tk.StringVar(value="Play")
        ttk.Button(nav_row, textvariable=self.play_btn_var, style="Primary.TButton", command=self.toggle_play).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Button(nav_row, text="Next >", style="Secondary.TButton", command=self.step_next).pack(side=tk.LEFT, padx=2)
        ttk.Button(nav_row, text="Last", style="Secondary.TButton", command=self.step_last).pack(side=tk.LEFT, padx=2)

        self.step_scale = ttk.Scale(nav_row, from_=0, to=0, orient=tk.HORIZONTAL, command=self._on_slider_move)
        self.step_scale.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=16)

        self.step_count_var = tk.StringVar(value="Line 0 / 0")
        ttk.Label(nav_row, textvariable=self.step_count_var, style="StepCount.TLabel").pack(side=tk.RIGHT)

        # Active statement highlight line directly underneath controls
        highlight_row = ttk.Frame(stepbar, style="Stepbar.TFrame")
        highlight_row.pack(fill=tk.X, pady=(8, 0))
        self.active_stmt_var = tk.StringVar(value="Select a line to inspect")
        ttk.Label(highlight_row, textvariable=self.active_stmt_var, style="ActiveStmt.TLabel").pack(side=tk.LEFT)
        self.active_meta_var = tk.StringVar(value="")
        ttk.Label(highlight_row, textvariable=self.active_meta_var, style="ActiveMeta.TLabel").pack(side=tk.RIGHT)

        self.active_note_var = tk.StringVar(value="")
        self.active_note_lbl = tk.Label(
            stepbar,
            textvariable=self.active_note_var,
            bg=BG_STEPBAR,
            fg=ACCENT_PLUM,
            font=("Consolas", 10),
            anchor="w",
            justify=tk.LEFT,
        )

        # 3. Spacious 2-Column Resizable Master-Detail Split (Full Remaining Height)
        main_split = tk.PanedWindow(
            self.root,
            orient=tk.HORIZONTAL,
            bg=BG_WINDOW,
            sashwidth=8,
            sashrelief=tk.FLAT,
            bd=0,
        )
        main_split.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 14))

        left_master = ttk.Frame(main_split, style="Panel.TFrame", padding=12)
        right_detail = ttk.Frame(main_split, style="Window.TFrame")
        main_split.add(left_master, minsize=480, stretch="always")
        main_split.add(right_detail, minsize=520, stretch="always")

        self._build_left_trace_panel(left_master)
        self._build_right_inspector_tabs(right_detail)

    def _build_left_trace_panel(self, parent: ttk.Frame) -> None:
        hdr = ttk.Frame(parent, style="Panel.TFrame")
        hdr.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(hdr, text="Rearranged Source Lines", style="Section.TLabel").pack(side=tk.LEFT)
        ttk.Label(hdr, text="Click any row or use Left/Right arrows", style="SubNote.TLabel").pack(side=tk.RIGHT)

        table_box = ttk.Frame(parent, style="Panel.TFrame")
        table_box.pack(fill=tk.BOTH, expand=True)

        cols = ("line", "addr", "stmt", "code", "mask")
        self.timeline_tree = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="browse")
        for cid, title, width, anchor in [
            ("line", "Line", 54, tk.CENTER),
            ("addr", "LOCCTR", 84, tk.CENTER),
            ("stmt", "Statement", 280, tk.W),
            ("code", "Object Code", 120, tk.W),
            ("mask", "Mask", 64, tk.CENTER),
        ]:
            self.timeline_tree.heading(cid, text=title)
            self.timeline_tree.column(cid, width=width, anchor=anchor, stretch=(cid == "stmt"))

        self.timeline_tree.tag_configure("even", background=BG_TABLE, foreground=FG_TEXT)
        self.timeline_tree.tag_configure("odd", background=BG_ROW_ALT, foreground=FG_TEXT)
        self.timeline_tree.tag_configure("comment", background=BG_TABLE, foreground=FG_MUTED)
        self.timeline_tree.tag_configure("error", background="#FCE8EC", foreground=STATUS_ERR)
        self.timeline_tree.tag_configure("reloc", background="#E7F2EC", foreground=STATUS_OK)
        self.timeline_tree.tag_configure("correction", background="#EFE8FA", foreground=ACCENT_PLUM)

        y_scroll = ttk.Scrollbar(table_box, orient=tk.VERTICAL, command=self.timeline_tree.yview)
        x_scroll = ttk.Scrollbar(parent, orient=tk.HORIZONTAL, command=self.timeline_tree.xview)
        self.timeline_tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        self.timeline_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        y_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        x_scroll.pack(fill=tk.X, pady=(2, 0))
        self.timeline_tree.bind("<<TreeviewSelect>>", self._on_timeline_select)

    def _build_right_inspector_tabs(self, parent: ttk.Frame) -> None:
        self.inspector_tabs = ttk.Notebook(parent)
        self.inspector_tabs.pack(fill=tk.BOTH, expand=True)

        # Tab 1: Object Program (H / T / E) — full width & height, never truncated
        tab_obj = ttk.Frame(self.inspector_tabs, style="Panel.TFrame", padding=12)
        self.inspector_tabs.add(tab_obj, text="  Object Program (H / T / E)  ")
        self._build_object_tab(tab_obj)

        # Tab 2: Symbol & Literal Tables — spacious vertical split
        tab_tables = ttk.Frame(self.inspector_tabs, style="Panel.TFrame", padding=12)
        self.inspector_tabs.add(tab_tables, text="  Symbol & Literal Tables  ")
        self._build_tables_tab(tab_tables)

        # Tab 3: Variable Rearrangement & Diagnostics
        tab_moves = ttk.Frame(self.inspector_tabs, style="Panel.TFrame", padding=12)
        self.inspector_tabs.add(tab_moves, text="  Rearrangement & Errors  ")
        self._build_moves_and_errors_tab(tab_moves)

    def _build_object_tab(self, parent: ttk.Frame) -> None:
        top = ttk.Frame(parent, style="Panel.TFrame")
        top.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(top, text="Object Records at Current Step", style="Section.TLabel").pack(side=tk.LEFT)
        ttk.Checkbutton(
            top,
            text="Show Raw File Lines",
            variable=self._show_raw_obj,
            style="PanelCheck.TCheckbutton",
            command=self._refresh_object_view_mode,
        ).pack(side=tk.RIGHT)

        # Structured Table Container
        self.obj_table_frame = ttk.Frame(parent, style="Panel.TFrame")
        self.obj_table_frame.pack(fill=tk.BOTH, expand=True)

        tree_row = ttk.Frame(self.obj_table_frame, style="Panel.TFrame")
        tree_row.pack(fill=tk.BOTH, expand=True)

        cols = ("rec", "start", "length", "mask", "state", "code")
        self.obj_tree = ttk.Treeview(tree_row, columns=cols, show="headings")
        for cid, title, w, anc in [
            ("rec", "Rec", 50, tk.CENTER),
            ("start", "Start", 82, tk.CENTER),
            ("length", "Bytes", 64, tk.CENTER),
            ("mask", "Mask", 64, tk.CENTER),
            ("state", "Status", 104, tk.CENTER),
            ("code", "Object Code / Details", 380, tk.W),
        ]:
            self.obj_tree.heading(cid, text=title)
            self.obj_tree.column(cid, width=w, anchor=anc, stretch=(cid == "code"))

        self.obj_tree.tag_configure("h_rec", background="#EFEAF7", foreground=ACCENT_PLUM)
        self.obj_tree.tag_configure("open_t", background="#E2EEF8", foreground=ACCENT_SLATE_DARK)
        self.obj_tree.tag_configure("corr_t", background="#F3ECFA", foreground=ACCENT_PLUM)
        self.obj_tree.tag_configure("reloc_t", background="#E7F3EE", foreground=STATUS_OK)
        self.obj_tree.tag_configure("even_t", background=BG_TABLE, foreground=FG_TEXT)
        self.obj_tree.tag_configure("odd_t", background=BG_ROW_ALT, foreground=FG_TEXT)
        self.obj_tree.tag_configure("e_rec", background="#EFEAF7", foreground=ACCENT_PLUM)

        obj_y = ttk.Scrollbar(tree_row, orient=tk.VERTICAL, command=self.obj_tree.yview)
        obj_x = ttk.Scrollbar(self.obj_table_frame, orient=tk.HORIZONTAL, command=self.obj_tree.xview)
        self.obj_tree.configure(yscrollcommand=obj_y.set, xscrollcommand=obj_x.set)
        self.obj_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        obj_y.pack(side=tk.RIGHT, fill=tk.Y)
        obj_x.pack(fill=tk.X, pady=(2, 0))

        # Optional Raw Text Container (hidden unless checkbox checked)
        self.obj_raw_frame = ttk.Frame(parent, style="Panel.TFrame")
        self.obj_raw_text = tk.Text(
            self.obj_raw_frame,
            bg=BG_TABLE,
            fg=FG_TEXT,
            font=("Consolas", 10),
            relief=tk.SOLID,
            bd=1,
            padx=12,
            pady=10,
            wrap=tk.NONE,
            state=tk.DISABLED,
        )
        raw_y = ttk.Scrollbar(self.obj_raw_frame, orient=tk.VERTICAL, command=self.obj_raw_text.yview)
        raw_x = ttk.Scrollbar(parent, orient=tk.HORIZONTAL, command=self.obj_raw_text.xview)
        self._obj_raw_x = raw_x
        self.obj_raw_text.configure(yscrollcommand=raw_y.set, xscrollcommand=raw_x.set)
        self.obj_raw_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        raw_y.pack(side=tk.RIGHT, fill=tk.Y)

    def _build_tables_tab(self, parent: ttk.Frame) -> None:
        v_split = tk.PanedWindow(
            parent,
            orient=tk.VERTICAL,
            bg=BG_PANEL,
            sashwidth=8,
            sashrelief=tk.FLAT,
            bd=0,
        )
        v_split.pack(fill=tk.BOTH, expand=True)

        sym_pane = ttk.Frame(v_split, style="Panel.TFrame")
        lit_pane = ttk.Frame(v_split, style="Panel.TFrame")
        v_split.add(sym_pane, minsize=220, stretch="always")
        v_split.add(lit_pane, minsize=180, stretch="always")

        ttk.Label(sym_pane, text="Symbol Table (SYMTAB)", style="Section.TLabel").pack(anchor=tk.W, pady=(0, 6))
        sym_box = ttk.Frame(sym_pane, style="Panel.TFrame")
        sym_box.pack(fill=tk.BOTH, expand=True)

        self.sym_tree = ttk.Treeview(sym_box, columns=("name", "addr", "def", "refs"), show="headings")
        for cid, title, w, anc in [
            ("name", "Symbol Name", 130, tk.W),
            ("addr", "Address", 100, tk.CENTER),
            ("def", "Defined", 90, tk.CENTER),
            ("refs", "Pending Forward References", 340, tk.W),
        ]:
            self.sym_tree.heading(cid, text=title)
            self.sym_tree.column(cid, width=w, anchor=anc, stretch=(cid == "refs"))
        self.sym_tree.tag_configure("undef", background="#FDF3E6", foreground=STATUS_WARN)
        self.sym_tree.tag_configure("even", background=BG_TABLE, foreground=FG_TEXT)
        self.sym_tree.tag_configure("odd", background=BG_ROW_ALT, foreground=FG_TEXT)

        sym_y = ttk.Scrollbar(sym_box, orient=tk.VERTICAL, command=self.sym_tree.yview)
        self.sym_tree.configure(yscrollcommand=sym_y.set)
        self.sym_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sym_y.pack(side=tk.RIGHT, fill=tk.Y)

        ttk.Label(lit_pane, text="Literal Table (LITTAB)", style="Section.TLabel").pack(anchor=tk.W, pady=(8, 6))
        lit_box = ttk.Frame(lit_pane, style="Panel.TFrame")
        lit_box.pack(fill=tk.BOTH, expand=True)

        self.lit_tree = ttk.Treeview(lit_box, columns=("lit", "len", "hex", "addr", "placed", "refs"), show="headings")
        for cid, title, w, anc in [
            ("lit", "Literal", 120, tk.W),
            ("len", "Bytes", 64, tk.CENTER),
            ("hex", "Hex Value", 100, tk.CENTER),
            ("addr", "Address", 90, tk.CENTER),
            ("placed", "Placed", 76, tk.CENTER),
            ("refs", "Pending Forward References", 220, tk.W),
        ]:
            self.lit_tree.heading(cid, text=title)
            self.lit_tree.column(cid, width=w, anchor=anc, stretch=(cid == "refs"))
        self.lit_tree.tag_configure("unplaced", background="#FDF3E6", foreground=STATUS_WARN)
        self.lit_tree.tag_configure("placed", background="#E8F4EE", foreground=STATUS_OK)

        lit_y = ttk.Scrollbar(lit_box, orient=tk.VERTICAL, command=self.lit_tree.yview)
        self.lit_tree.configure(yscrollcommand=lit_y.set)
        self.lit_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        lit_y.pack(side=tk.RIGHT, fill=tk.Y)

    def _build_moves_and_errors_tab(self, parent: ttk.Frame) -> None:
        v_split = tk.PanedWindow(
            parent,
            orient=tk.VERTICAL,
            bg=BG_PANEL,
            sashwidth=8,
            sashrelief=tk.FLAT,
            bd=0,
        )
        v_split.pack(fill=tk.BOTH, expand=True)

        moves_pane = ttk.Frame(v_split, style="Panel.TFrame")
        err_pane = ttk.Frame(v_split, style="Panel.TFrame")
        v_split.add(moves_pane, minsize=240, stretch="always")
        v_split.add(err_pane, minsize=140, stretch="always")

        ttk.Label(moves_pane, text="Variable Rearrangement Decisions", style="Section.TLabel").pack(
            anchor=tk.W, pady=(0, 6)
        )
        m_box = ttk.Frame(moves_pane, style="Panel.TFrame")
        m_box.pack(fill=tk.BOTH, expand=True)

        self.rearrange_tree = ttk.Treeview(
            m_box,
            columns=("var", "line", "addrs", "status", "reason"),
            show="headings",
        )
        for cid, title, w, anc in [
            ("var", "Variable", 95, tk.W),
            ("line", "Orig Line", 78, tk.CENTER),
            ("addrs", "Original -> Final", 140, tk.CENTER),
            ("status", "Moved", 75, tk.CENTER),
            ("reason", "Reason / Preventing Instruction", 320, tk.W),
        ]:
            self.rearrange_tree.heading(cid, text=title)
            self.rearrange_tree.column(cid, width=w, anchor=anc, stretch=(cid == "reason"))
        self.rearrange_tree.tag_configure("moved", background="#E7F3EE", foreground=STATUS_OK)
        self.rearrange_tree.tag_configure("blocked", background="#F1EAF9", foreground=ACCENT_PLUM)

        m_y = ttk.Scrollbar(m_box, orient=tk.VERTICAL, command=self.rearrange_tree.yview)
        m_x = ttk.Scrollbar(moves_pane, orient=tk.HORIZONTAL, command=self.rearrange_tree.xview)
        self.rearrange_tree.configure(yscrollcommand=m_y.set, xscrollcommand=m_x.set)
        self.rearrange_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        m_y.pack(side=tk.RIGHT, fill=tk.Y)
        m_x.pack(fill=tk.X, pady=(2, 0))

        ttk.Label(err_pane, text="Errors & Warnings", style="Section.TLabel").pack(anchor=tk.W, pady=(8, 6))
        self.error_text = tk.Text(
            err_pane,
            bg=BG_TABLE,
            fg=STATUS_ERR,
            font=("Consolas", 10),
            relief=tk.SOLID,
            bd=1,
            padx=10,
            pady=8,
            wrap=tk.WORD,
            state=tk.DISABLED,
        )
        self.error_text.pack(fill=tk.BOTH, expand=True)

    def _refresh_object_view_mode(self) -> None:
        if self._show_raw_obj.get():
            self.obj_table_frame.pack_forget()
            self.obj_raw_frame.pack(fill=tk.BOTH, expand=True)
            self._obj_raw_x.pack(fill=tk.X, pady=(2, 0))
        else:
            self._obj_raw_x.pack_forget()
            self.obj_raw_frame.pack_forget()
            self.obj_table_frame.pack(fill=tk.BOTH, expand=True)

    def _bind_shortcuts(self) -> None:
        self.root.bind("<Left>", lambda e: self.step_prev())
        self.root.bind("<Right>", lambda e: self.step_next())
        self.root.bind("<Home>", lambda e: self.step_first())
        self.root.bind("<End>", lambda e: self.step_last())

    def open_source_editor(self) -> None:
        if self._editor_win is not None and self._editor_win.winfo_exists():
            self._editor_win.lift()
            return

        win = tk.Toplevel(self.root)
        win.title("Edit SIC/XE Source")
        win.geometry("800x640")
        win.configure(bg=BG_PANEL)
        self._editor_win = win

        bar = ttk.Frame(win, style="Panel.TFrame", padding=(12, 10))
        bar.pack(fill=tk.X)
        ttk.Label(bar, text="Source Code Editor", style="Section.TLabel").pack(side=tk.LEFT)

        def apply_and_assemble() -> None:
            if self._editor_box is not None:
                self.source_text = self._editor_box.get("1.0", "end-1c")
                self.run_assembly()

        ttk.Button(bar, text="Apply & Assemble", style="Primary.TButton", command=apply_and_assemble).pack(side=tk.RIGHT)

        ed_frame = ttk.Frame(win, style="Panel.TFrame", padding=(12, 0, 12, 12))
        ed_frame.pack(fill=tk.BOTH, expand=True)
        txt = tk.Text(
            ed_frame,
            bg=BG_TABLE,
            fg=FG_TEXT,
            insertbackground=ACCENT_PLUM,
            selectbackground=ACCENT_SLATE,
            selectforeground="#FFFFFF",
            font=("Consolas", 11),
            relief=tk.SOLID,
            bd=1,
            padx=12,
            pady=10,
            undo=True,
            wrap=tk.NONE,
        )
        txt.insert("1.0", self.source_text)
        y_sc = ttk.Scrollbar(ed_frame, orient=tk.VERTICAL, command=txt.yview)
        txt.configure(yscrollcommand=y_sc.set)
        txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        y_sc.pack(side=tk.RIGHT, fill=tk.Y)
        self._editor_box = txt

    def load_file(self, path: Path) -> None:
        try:
            self.source_text = path.read_text(encoding="utf-8")
        except Exception as exc:
            messagebox.showerror("Error", str(exc), parent=self.root)
            return
        self.current_file = path
        if self._editor_box is not None and self._editor_win is not None and self._editor_win.winfo_exists():
            self._editor_box.delete("1.0", tk.END)
            self._editor_box.insert("1.0", self.source_text)
        self.run_assembly()

    def prompt_open_file(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="Open SIC/XE Source",
            filetypes=[("Text Files", "*.txt *.asm"), ("All Files", "*.*")],
        )
        if selected:
            self.load_file(Path(selected))

    def prompt_save_outputs(self) -> None:
        if self.output is None:
            return
        target_dir = filedialog.askdirectory(
            parent=self.root,
            title="Select Output Folder",
            initialdir=str(self.current_file.parent if self.current_file else Path.cwd()),
        )
        if not target_dir:
            return
        stem = "TESTFW_student"
        if self.current_file is not None and self.current_file.stem.upper() != "TESTFW":
            stem = f"{self.current_file.stem}_student"
        paths = TraceReporter.write_deliverables(self.output, Path(target_dir), stem_prefix=stem)
        messagebox.showinfo(
            "Saved",
            f"Saved:\n{paths['rearranged'].name}\n{paths['obj'].name}\n{paths['trace'].name}",
            parent=self.root,
        )

    def run_assembly(self) -> None:
        self.stop_play()
        if self._editor_box is not None and self._editor_win is not None and self._editor_win.winfo_exists():
            self.source_text = self._editor_box.get("1.0", "end-1c")
        self.output = OnePassAssembler(print_errors_to_console=False).assemble_text(self.source_text)
        self._populate_views()
        if self.output.trace:
            self.select_step(0)

    def _populate_views(self) -> None:
        for item in self.timeline_tree.get_children():
            self.timeline_tree.delete(item)
        for item in self.rearrange_tree.get_children():
            self.rearrange_tree.delete(item)

        if self.output is None:
            return

        fname = self.current_file.name if self.current_file else "Edited Source"
        pname = self.output.program_name.strip() or "(unnamed)"
        self.summary_var.set(
            f"File: {fname}   |   Program: {pname}   |   Start: {self.output.start_addr:06X}   |   "
            f"Length: {self.output.program_length:06X}   |   Entry: {self.output.entry_addr:06X}   |   "
            f"Errors: {len(self.output.all_errors)}"
        )

        for idx, snap in enumerate(self.output.trace):
            if snap.errors:
                tag = "error"
            elif snap.is_comment:
                tag = "comment"
            elif snap.notes:
                tag = "correction"
            elif snap.reloc_mask != 0:
                tag = "reloc"
            else:
                tag = "even" if idx % 2 == 0 else "odd"

            mask_str = f"{snap.reloc_mask:03X}" if (snap.object_code or snap.reloc_mask) else "-"
            self.timeline_tree.insert(
                "",
                tk.END,
                iid=str(idx),
                values=(
                    snap.line_no,
                    f"{snap.line_addr:06X}",
                    snap.statement.strip(),
                    snap.object_code or "-",
                    mask_str,
                ),
                tags=(tag,),
            )

        self.step_scale.configure(from_=0, to=max(0, len(self.output.trace) - 1))

        for dec in self.output.rearrangement.report:
            self.rearrange_tree.insert(
                "",
                tk.END,
                values=(
                    dec.label,
                    dec.original_line_no,
                    f"{dec.original_addr:06X} -> {dec.final_addr:06X}",
                    "YES" if dec.moved else "NO",
                    dec.reason,
                ),
                tags=("moved" if dec.moved else "blocked",),
            )

        self.error_text.configure(state=tk.NORMAL)
        self.error_text.delete("1.0", tk.END)
        if self.output.all_errors:
            self.error_text.configure(fg=STATUS_ERR)
            for err in self.output.all_errors:
                self.error_text.insert(tk.END, f"• {err}\n")
        else:
            self.error_text.configure(fg=STATUS_OK)
            self.error_text.insert(tk.END, "No errors detected.")
        self.error_text.configure(state=tk.DISABLED)

    def select_step(self, idx: int) -> None:
        if self.output is None or not self.output.trace:
            return
        idx = max(0, min(idx, len(self.output.trace) - 1))
        self.current_step_idx = idx
        snap = self.output.trace[idx]

        iid = str(idx)
        if self.timeline_tree.exists(iid):
            if self.timeline_tree.selection() != (iid,):
                self.timeline_tree.selection_set(iid)
            self.timeline_tree.see(iid)

        self._updating_slider = True
        self.step_scale.set(idx)
        self._updating_slider = False

        self.step_count_var.set(f"Line {idx + 1} / {len(self.output.trace)}")
        self._render_inspector(snap)

    def _render_inspector(self, snap: TraceSnapshot) -> None:
        self.active_stmt_var.set(f"Line {snap.line_no}:   {snap.statement.strip()}")
        code_disp = snap.object_code if snap.object_code else "none"
        self.active_meta_var.set(
            f"LOCCTR: {snap.line_addr:06X} -> {snap.next_locctr:06X}   |   "
            f"Code: {code_disp}   |   Mask: {snap.reloc_mask:03X}"
        )

        diag = list(snap.notes) + list(snap.errors)
        if diag:
            self.active_note_lbl.configure(fg=STATUS_ERR if snap.errors else ACCENT_PLUM)
            self.active_note_var.set("  |  ".join(diag))
            self.active_note_lbl.pack(fill=tk.X, pady=(4, 0))
        else:
            self.active_note_var.set("")
            self.active_note_lbl.pack_forget()

        # Symbol Table
        for item in self.sym_tree.get_children():
            self.sym_tree.delete(item)
        for s_idx, s in enumerate(snap.symtab):
            addr_s = f"{s.address:06X}" if s.defined else "------"
            refs_s = ", ".join(f"@{r.instr_addr:06X} (line {r.rearranged_line_no})" for r in s.pending_refs) or "None"
            tag = "undef" if not s.defined else ("even" if s_idx % 2 == 0 else "odd")
            self.sym_tree.insert(
                "",
                tk.END,
                values=(s.name, addr_s, "Yes" if s.defined else "No", refs_s),
                tags=(tag,),
            )

        # Literal Table
        for item in self.lit_tree.get_children():
            self.lit_tree.delete(item)
        for l in snap.littab:
            addr_l = f"{l.address:06X}" if l.placed else "------"
            refs_l = ", ".join(f"@{r.instr_addr:06X} (line {r.rearranged_line_no})" for r in l.pending_refs) or "None"
            self.lit_tree.insert(
                "",
                tk.END,
                values=(l.text, l.length, l.hex_bytes, addr_l, "Yes" if l.placed else "No", refs_l),
                tags=("placed" if l.placed else "unplaced",),
            )

        # Structured Object Program Table + Raw View
        for item in self.obj_tree.get_children():
            self.obj_tree.delete(item)

        raw_lines = []
        if snap.h_record:
            raw_lines.append(snap.h_record)
            h_name = snap.h_record[2:8].strip() or "(unnamed)"
            h_parts = snap.h_record[9:].split()
            h_start = h_parts[0] if len(h_parts) > 0 else "000000"
            h_len = h_parts[1] if len(h_parts) > 1 else "000000"
            self.obj_tree.insert(
                "",
                tk.END,
                values=("H", h_start, h_len, "-", "Header", f"Program Name: {h_name}"),
                tags=("h_rec",),
            )

        last_id = None
        for t_idx, t_rec in enumerate(snap.t_records):
            raw_lines.append(t_rec.format_record(mark_open=True))
            if t_rec.is_open:
                state_lbl, tag = "Open", "open_t"
            elif t_rec.is_correction:
                state_lbl, tag = "Correction", "corr_t"
            elif t_rec.mask != 0:
                state_lbl, tag = "Relocatable", "reloc_t"
            else:
                state_lbl, tag = "Closed", ("even_t" if t_idx % 2 == 0 else "odd_t")

            last_id = self.obj_tree.insert(
                "",
                tk.END,
                values=(
                    "T",
                    f"{t_rec.start_addr:06X}",
                    f"{t_rec.byte_length:02X}",
                    f"{t_rec.mask:03X}",
                    state_lbl,
                    " ".join(t_rec.object_items),
                ),
                tags=(tag,),
            )

        if snap.has_e_record and snap.e_record:
            raw_lines.append(snap.e_record)
            e_addr = snap.e_record[2:].strip()
            last_id = self.obj_tree.insert(
                "",
                tk.END,
                values=("E", e_addr, "-", "-", "End", f"Execution Entry Address: {e_addr}"),
                tags=("e_rec",),
            )

        if last_id is not None:
            self.obj_tree.see(last_id)

        self.obj_raw_text.configure(state=tk.NORMAL)
        self.obj_raw_text.delete("1.0", tk.END)
        self.obj_raw_text.insert("1.0", "\n".join(raw_lines))
        self.obj_raw_text.see(tk.END)
        self.obj_raw_text.configure(state=tk.DISABLED)

    def _on_timeline_select(self, _event: tk.Event) -> None:
        sel = self.timeline_tree.selection()
        if sel:
            idx = int(sel[0])
            if idx != self.current_step_idx:
                self.select_step(idx)

    def _on_slider_move(self, raw_val: str) -> None:
        if not self._updating_slider:
            idx = int(round(float(raw_val)))
            if idx != self.current_step_idx:
                self.select_step(idx)

    def step_first(self) -> None:
        self.stop_play()
        self.select_step(0)

    def step_prev(self) -> None:
        self.stop_play()
        self.select_step(self.current_step_idx - 1)

    def step_next(self) -> None:
        self.stop_play()
        self.select_step(self.current_step_idx + 1)

    def step_last(self) -> None:
        self.stop_play()
        if self.output and self.output.trace:
            self.select_step(len(self.output.trace) - 1)

    def toggle_play(self) -> None:
        if self.is_playing:
            self.stop_play()
        elif self.output and self.output.trace:
            if self.current_step_idx >= len(self.output.trace) - 1:
                self.select_step(0)
            self.is_playing = True
            self.play_btn_var.set("Pause")
            self._play_tick()

    def stop_play(self) -> None:
        self.is_playing = False
        self.play_btn_var.set("Play")
        if self._play_after_id is not None:
            self.root.after_cancel(self._play_after_id)
            self._play_after_id = None

    def _play_tick(self) -> None:
        if not self.is_playing or self.output is None:
            return
        if self.current_step_idx < len(self.output.trace) - 1:
            self.select_step(self.current_step_idx + 1)
            self._play_after_id = self.root.after(450, self._play_tick)
        else:
            self.stop_play()


def launch_gui(initial_file: Optional[Path] = None) -> None:
    _enable_dpi()
    root = tk.Tk()
    AssemblerGUI(root, initial_file=initial_file)
    root.mainloop()
