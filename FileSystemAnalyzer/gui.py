"""
gui.py
Tkinter / ttk desktop GUI for the File System Analyzer application.
Keeps UI rendering separate from OS and file analysis logic, using
background threads + a thread-safe Queue for responsive scanning.
"""

import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from disk_analysis import (
    calculate_directory_size,
    find_largest_files,
    get_disk_usage,
)
from duplicate_detection import find_duplicates
from file_operations import (
    FileEntry,
    analyze_file_types,
    get_file_metadata,
    list_directory,
)
from report_generator import export_entries_to_csv
from search import search_files
from sorting import SORT_OPTIONS, sort_entries
from utils import format_size, is_valid_directory, open_in_file_explorer


class FileDetailsWindow(tk.Toplevel):
    """Modal/independent details dialog shown when a user double-clicks a file."""

    def __init__(self, parent, entry: FileEntry):
        super().__init__(parent)
        self.entry = entry
        self.title(f"File Details - {entry.name}")
        self.geometry("680x520")
        self.minsize(560, 440)
        self.configure(bg="#F4F6F9")
        self.transient(parent)

        self._build_ui()

    def _build_ui(self):
        container = ttk.Frame(self, padding=16)
        container.pack(fill=tk.BOTH, expand=True)

        header = ttk.Label(
            container,
            text=self.entry.name,
            font=("Segoe UI", 14, "bold"),
        )
        header.pack(anchor=tk.W, pady=(0, 4))

        sub = ttk.Label(
            container,
            text=f"Type: {self.entry.file_type}",
            foreground="#4B5563",
        )
        sub.pack(anchor=tk.W, pady=(0, 12))

        details_frame = ttk.LabelFrame(container, text="Metadata", padding=12)
        details_frame.pack(fill=tk.X, pady=(0, 10))
        details_frame.columnconfigure(1, weight=1)

        rows = [
            ("File Name:", self.entry.name),
            ("Full Path:", self.entry.path),
            ("File Type:", self.entry.file_type),
            (
                "File Size:",
                (
                    "<DIR>"
                    if self.entry.is_dir
                    else f"{self.entry.size_display} ({self.entry.size_bytes:,} bytes)"
                ),
            ),
            ("Created Date:", self.entry.created_display),
            ("Modified Date:", self.entry.modified_display),
            ("Last Accessed Date:", self.entry.accessed_display),
        ]

        for idx, (label_text, value_text) in enumerate(rows):
            ttk.Label(
                details_frame, text=label_text, font=("Segoe UI", 9, "bold")
            ).grid(row=idx, column=0, sticky=tk.NW, padx=(0, 12), pady=3)
            val_label = ttk.Label(
                details_frame, text=value_text, wraplength=470, justify=tk.LEFT
            )
            val_label.grid(row=idx, column=1, sticky=tk.W, pady=3)

        perms = self.entry.permissions_info
        perm_frame = ttk.LabelFrame(container, text="Permissions Analysis", padding=12)
        perm_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 12))
        perm_frame.columnconfigure(1, weight=1)

        perm_rows = [
            ("Read Permission:", "Allowed" if perms.get("read") else "Denied"),
            ("Write Permission:", "Allowed" if perms.get("write") else "Denied"),
            ("Execute Permission:", "Allowed" if perms.get("execute") else "Denied"),
            ("Summary:", perms.get("readable", "N/A")),
            (
                "Mode (os.stat):",
                f"{perms.get('mode_string', 'Unavailable')}  ({perms.get('octal_mode', 'N/A')})",
            ),
        ]

        for idx, (label_text, value_text) in enumerate(perm_rows):
            ttk.Label(
                perm_frame, text=label_text, font=("Segoe UI", 9, "bold")
            ).grid(row=idx, column=0, sticky=tk.W, padx=(0, 12), pady=2)
            ttk.Label(perm_frame, text=value_text).grid(
                row=idx, column=1, sticky=tk.W, pady=2
            )

        note_lbl = ttk.Label(
            perm_frame,
            text=perms.get("platform_note", ""),
            foreground="#4B5563",
            wraplength=600,
            justify=tk.LEFT,
        )
        note_lbl.grid(
            row=len(perm_rows), column=0, columnspan=2, sticky=tk.W, pady=(8, 0)
        )

        btn_row = ttk.Frame(container)
        btn_row.pack(fill=tk.X)

        ttk.Button(
            btn_row,
            text="Open Containing Folder",
            command=self._open_folder,
        ).pack(side=tk.LEFT)

        ttk.Button(btn_row, text="Close", command=self.destroy).pack(side=tk.RIGHT)

    def _open_folder(self):
        try:
            open_in_file_explorer(self.entry.path)
        except Exception as exc:
            messagebox.showerror("Open Folder Error", str(exc), parent=self)


class FileSystemAnalyzerApp:
    """Main desktop GUI controller for the File System Analyzer."""

    CHART_COLORS = [
        "#2563EB",
        "#059669",
        "#D97706",
        "#7C3AED",
        "#DC2626",
        "#0891B2",
        "#DB2777",
        "#4F46E5",
        "#65A30D",
        "#6B7280",
    ]

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("File System Analyzer - Operating System Mini Project")
        self.root.geometry("1280x800")
        self.root.minsize(1020, 660)

        # Application state
        self.current_directory = ""
        self.directory_entries: list[FileEntry] = []
        self.displayed_entries: list[FileEntry] = []
        self.entry_by_iid: dict[str, FileEntry] = {}
        self.largest_by_iid: dict[str, FileEntry] = {}
        self.duplicate_by_iid: dict[str, dict] = {}
        self.is_search_active = False

        # Background thread coordination
        self.ui_queue: queue.Queue = queue.Queue()
        self.active_cancel_event: threading.Event | None = None
        self.active_task_id = 0
        self.last_file_type_counts: dict[str, int] = {}

        # Tkinter variables
        self.path_var = tk.StringVar(value="No folder selected")
        self.search_query_var = tk.StringVar()
        self.search_ext_var = tk.StringVar()
        self.search_recursive_var = tk.BooleanVar(value=True)
        self.sort_by_var = tk.StringVar(value="Name")
        self.sort_order_var = tk.StringVar(value="Ascending")
        self.folders_first_var = tk.BooleanVar(value=True)

        # Disk usage variables
        self.disk_drive_var = tk.StringVar(value="Drive: —")
        self.disk_total_var = tk.StringVar(value="Total Space: —")
        self.disk_used_var = tk.StringVar(value="Used Space: —")
        self.disk_free_var = tk.StringVar(value="Free Space: —")
        self.disk_pct_var = tk.StringVar(value="0.0% Used")
        self.disk_progress_var = tk.DoubleVar(value=0.0)

        # Directory size variables
        self.dir_size_name_var = tk.StringVar(value="Directory Name: —")
        self.dir_size_total_var = tk.StringVar(value="Total Size: —")
        self.dir_size_files_var = tk.StringVar(value="Number of Files: —")
        self.dir_size_dirs_var = tk.StringVar(value="Number of Subdirectories: —")
        self.dir_size_warn_var = tk.StringVar(value="")

        # File type analysis variables
        self.ftype_recursive_var = tk.BooleanVar(value=False)

        # Largest files variables
        self.top_n_var = tk.IntVar(value=20)

        # Duplicate finder variables
        self.dup_summary_var = tk.StringVar(
            value="Select a folder and click 'Scan for Duplicates' (read-only SHA-256 analysis)."
        )

        # Status bar variables
        self.status_dir_var = tk.StringVar(value="Directory: None")
        self.status_files_var = tk.StringVar(value="Files: 0")
        self.status_folders_var = tk.StringVar(value="Folders: 0")
        self.status_search_var = tk.StringVar(value="Search Results: —")
        self.status_op_var = tk.StringVar(value="Status: Ready — Please browse a folder")

        self._configure_style()
        self._build_layout()
        self._poll_ui_queue()

    # ------------------------------------------------------------------
    # Styling and UI Construction
    # ------------------------------------------------------------------
    def _configure_style(self):
        self.root.configure(bg="#F4F6F9")
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(".", font=("Segoe UI", 9))
        style.configure("TFrame", background="#F4F6F9")
        style.configure("Card.TFrame", background="#FFFFFF")
        style.configure("TLabel", background="#F4F6F9", foreground="#1F2937")
        style.configure("Header.TLabel", font=("Segoe UI", 15, "bold"), foreground="#111827")
        style.configure("SubHeader.TLabel", font=("Segoe UI", 9), foreground="#4B5563")
        style.configure("TLabelframe", background="#F4F6F9")
        style.configure(
            "TLabelframe.Label",
            background="#F4F6F9",
            foreground="#111827",
            font=("Segoe UI", 9, "bold"),
        )
        style.configure("Primary.TButton", font=("Segoe UI", 9, "bold"))
        style.configure("Treeview", rowheight=24, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))
        style.configure("Status.TLabel", background="#E5E7EB", foreground="#111827", padding=(8, 4))

    def _build_layout(self):
        # Top Header + Toolbar
        top_frame = ttk.Frame(self.root, padding=(12, 10, 12, 6))
        top_frame.pack(fill=tk.X)

        title_row = ttk.Frame(top_frame)
        title_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(
            title_row, text="File System Analyzer", style="Header.TLabel"
        ).pack(side=tk.LEFT)
        ttk.Label(
            title_row,
            text="  |  Read-Only OS File System & Disk Analysis Tool",
            style="SubHeader.TLabel",
        ).pack(side=tk.LEFT, pady=(4, 0))

        # Navigation & Folder Bar
        nav_frame = ttk.Frame(top_frame)
        nav_frame.pack(fill=tk.X, pady=(0, 6))

        ttk.Button(
            nav_frame,
            text="Browse Folder",
            style="Primary.TButton",
            command=self.browse_directory,
        ).pack(side=tk.LEFT, padx=(0, 8))

        path_entry = ttk.Entry(
            nav_frame, textvariable=self.path_var, state="readonly"
        )
        path_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

        ttk.Button(
            nav_frame, text="Refresh", command=self.refresh_current_directory
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            nav_frame, text="Export CSV", command=self.export_csv_report
        ).pack(side=tk.LEFT)

        # Search and Sorting Bar
        controls_frame = ttk.Frame(top_frame)
        controls_frame.pack(fill=tk.X)

        # Search Group
        search_box = ttk.LabelFrame(controls_frame, text="File Search", padding=(8, 4))
        search_box.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

        ttk.Label(search_box, text="Keyword:").pack(side=tk.LEFT, padx=(0, 4))
        search_entry = ttk.Entry(
            search_box, textvariable=self.search_query_var, width=22
        )
        search_entry.pack(side=tk.LEFT, padx=(0, 8))
        search_entry.bind("<Return>", lambda _e: self.start_search())

        ttk.Label(search_box, text="Extension:").pack(side=tk.LEFT, padx=(0, 4))
        ext_entry = ttk.Entry(
            search_box, textvariable=self.search_ext_var, width=9
        )
        ext_entry.pack(side=tk.LEFT, padx=(0, 8))
        ext_entry.bind("<Return>", lambda _e: self.start_search())

        ttk.Checkbutton(
            search_box,
            text="Subfolders",
            variable=self.search_recursive_var,
        ).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            search_box, text="Search", command=self.start_search
        ).pack(side=tk.LEFT, padx=(0, 4))

        ttk.Button(
            search_box, text="Clear Search", command=self.clear_search
        ).pack(side=tk.LEFT)

        # Sorting Group
        sort_box = ttk.LabelFrame(controls_frame, text="Sorting", padding=(8, 4))
        sort_box.pack(side=tk.LEFT)

        ttk.Label(sort_box, text="Sort By:").pack(side=tk.LEFT, padx=(0, 4))
        sort_combo = ttk.Combobox(
            sort_box,
            textvariable=self.sort_by_var,
            values=SORT_OPTIONS,
            state="readonly",
            width=16,
        )
        sort_combo.pack(side=tk.LEFT, padx=(0, 6))
        sort_combo.bind("<<ComboboxSelected>>", lambda _e: self.apply_sorting())

        order_combo = ttk.Combobox(
            sort_box,
            textvariable=self.sort_order_var,
            values=("Ascending", "Descending"),
            state="readonly",
            width=11,
        )
        order_combo.pack(side=tk.LEFT, padx=(0, 6))
        order_combo.bind("<<ComboboxSelected>>", lambda _e: self.apply_sorting())

        ttk.Checkbutton(
            sort_box,
            text="Folders First",
            variable=self.folders_first_var,
            command=self.apply_sorting,
        ).pack(side=tk.LEFT)

        # Main Split Area (Notebook + Right Sidebar)
        main_body = ttk.Frame(self.root, padding=(12, 4, 12, 6))
        main_body.pack(fill=tk.BOTH, expand=True)

        self.notebook = ttk.Notebook(main_body)
        self.notebook.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))

        self._build_explorer_tab()
        self._build_analysis_tab()
        self._build_largest_files_tab()
        self._build_duplicates_tab()
        self._build_sidebar(main_body)
        self._build_status_bar()

    def _build_explorer_tab(self):
        tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(tab, text="File Explorer & Metadata")

        # Empty/info banner
        self.explorer_banner_var = tk.StringVar(
            value="Click 'Browse Folder' to select a directory and inspect its files and metadata."
        )
        banner = ttk.Label(
            tab,
            textvariable=self.explorer_banner_var,
            foreground="#374151",
            padding=(4, 2),
        )
        banner.pack(fill=tk.X, pady=(0, 6))

        table_container = ttk.Frame(tab)
        table_container.pack(fill=tk.BOTH, expand=True)

        columns = (
            "name",
            "type",
            "size",
            "modified",
            "created",
            "permissions",
            "path",
        )
        self.file_tree = ttk.Treeview(
            table_container, columns=columns, show="headings", selectmode="browse"
        )

        headings = {
            "name": ("File Name", 200, tk.W, "Name"),
            "type": ("File Type", 120, tk.W, "File Type"),
            "size": ("File Size", 95, tk.E, "File Size"),
            "modified": ("Modified Date", 145, tk.W, "Modification Date"),
            "created": ("Created Date", 145, tk.W, None),
            "permissions": ("Permissions", 90, tk.CENTER, None),
            "path": ("File Path", 280, tk.W, None),
        }

        for col_id, (title, width, anchor, sort_field) in headings.items():
            if sort_field:
                self.file_tree.heading(
                    col_id,
                    text=title,
                    command=lambda f=sort_field: self._on_heading_click(f),
                )
            else:
                self.file_tree.heading(col_id, text=title)
            self.file_tree.column(col_id, width=width, minwidth=70, anchor=anchor)

        y_scroll = ttk.Scrollbar(
            table_container, orient=tk.VERTICAL, command=self.file_tree.yview
        )
        x_scroll = ttk.Scrollbar(
            table_container, orient=tk.HORIZONTAL, command=self.file_tree.xview
        )
        self.file_tree.configure(
            yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set
        )

        self.file_tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        table_container.rowconfigure(0, weight=1)
        table_container.columnconfigure(0, weight=1)

        self.file_tree.tag_configure("folder", foreground="#1D4ED8")
        self.file_tree.tag_configure("file", foreground="#111827")

        self.file_tree.bind("<Double-1>", self._on_file_double_click)

        # Action bar under table
        action_bar = ttk.Frame(tab, padding=(0, 6, 0, 0))
        action_bar.pack(fill=tk.X)
        ttk.Label(
            action_bar,
            text="Tip: Double-click any item to view full metadata and permissions.",
            foreground="#4B5563",
        ).pack(side=tk.LEFT)
        ttk.Button(
            action_bar,
            text="Open Containing Folder",
            command=self._open_selected_explorer_item,
        ).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(
            action_bar,
            text="Inspect Selected Details",
            command=self._inspect_selected_explorer_item,
        ).pack(side=tk.RIGHT)

    def _build_analysis_tab(self):
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="Directory Size & File Types")

        # Directory Size Card
        dir_card = ttk.LabelFrame(
            tab, text="Directory Size Analysis (Recursive)", padding=12
        )
        dir_card.pack(fill=tk.X, pady=(0, 10))

        top_dir_row = ttk.Frame(dir_card)
        top_dir_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Button(
            top_dir_row,
            text="Calculate Directory Size",
            style="Primary.TButton",
            command=self.start_directory_size_analysis,
        ).pack(side=tk.LEFT)
        ttk.Label(
            top_dir_row,
            text="  Traverses subdirectories via os.walk() safely without following symbolic links.",
            foreground="#4B5563",
        ).pack(side=tk.LEFT)

        stats_grid = ttk.Frame(dir_card)
        stats_grid.pack(fill=tk.X)
        stats_grid.columnconfigure(0, weight=1)
        stats_grid.columnconfigure(1, weight=1)

        ttk.Label(stats_grid, textvariable=self.dir_size_name_var).grid(
            row=0, column=0, sticky=tk.W, pady=2
        )
        ttk.Label(
            stats_grid,
            textvariable=self.dir_size_total_var,
            font=("Segoe UI", 9, "bold"),
        ).grid(row=0, column=1, sticky=tk.W, pady=2)
        ttk.Label(stats_grid, textvariable=self.dir_size_files_var).grid(
            row=1, column=0, sticky=tk.W, pady=2
        )
        ttk.Label(stats_grid, textvariable=self.dir_size_dirs_var).grid(
            row=1, column=1, sticky=tk.W, pady=2
        )
        ttk.Label(
            dir_card, textvariable=self.dir_size_warn_var, foreground="#B45309"
        ).pack(anchor=tk.W, pady=(4, 0))

        # File Type Analysis Card
        ftype_card = ttk.LabelFrame(
            tab, text="File Type Breakdown & Chart", padding=12
        )
        ftype_card.pack(fill=tk.BOTH, expand=True)

        ftype_controls = ttk.Frame(ftype_card)
        ftype_controls.pack(fill=tk.X, pady=(0, 8))

        ttk.Button(
            ftype_controls,
            text="Analyze File Types",
            style="Primary.TButton",
            command=self.start_file_type_analysis,
        ).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Checkbutton(
            ftype_controls,
            text="Include Subfolders",
            variable=self.ftype_recursive_var,
        ).pack(side=tk.LEFT)

        split_ftype = ttk.Frame(ftype_card)
        split_ftype.pack(fill=tk.BOTH, expand=True)

        # Left Table
        tbl_wrap = ttk.Frame(split_ftype)
        tbl_wrap.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 12))

        self.ftype_tree = ttk.Treeview(
            tbl_wrap,
            columns=("category", "count", "share"),
            show="headings",
            height=12,
        )
        self.ftype_tree.heading("category", text="File Category")
        self.ftype_tree.heading("count", text="Count")
        self.ftype_tree.heading("share", text="Share")
        self.ftype_tree.column("category", width=155, anchor=tk.W)
        self.ftype_tree.column("count", width=65, anchor=tk.E)
        self.ftype_tree.column("share", width=70, anchor=tk.E)

        ft_scroll = ttk.Scrollbar(
            tbl_wrap, orient=tk.VERTICAL, command=self.ftype_tree.yview
        )
        self.ftype_tree.configure(yscrollcommand=ft_scroll.set)
        self.ftype_tree.pack(side=tk.LEFT, fill=tk.Y)
        ft_scroll.pack(side=tk.LEFT, fill=tk.Y)

        # Right Canvas Bar Chart
        chart_frame = ttk.Frame(split_ftype)
        chart_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.ftype_canvas = tk.Canvas(
            chart_frame,
            bg="#FFFFFF",
            highlightthickness=1,
            highlightbackground="#D1D5DB",
        )
        self.ftype_canvas.pack(fill=tk.BOTH, expand=True)
        self.ftype_canvas.bind("<Configure>", lambda _e: self._draw_file_type_chart())
        self.ftype_canvas.bind("<Map>", lambda _e: self._draw_file_type_chart())

    def _build_largest_files_tab(self):
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="Largest Files")

        top_bar = ttk.Frame(tab)
        top_bar.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(top_bar, text="Number of files to display:").pack(
            side=tk.LEFT, padx=(0, 6)
        )
        top_spin = ttk.Spinbox(
            top_bar, from_=1, to=200, textvariable=self.top_n_var, width=6
        )
        top_spin.pack(side=tk.LEFT, padx=(0, 10))

        ttk.Button(
            top_bar,
            text="Scan Largest Files",
            style="Primary.TButton",
            command=self.start_largest_files_scan,
        ).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            top_bar,
            text="Open Containing Folder",
            command=self._open_selected_largest_folder,
        ).pack(side=tk.RIGHT)

        table_wrap = ttk.Frame(tab)
        table_wrap.pack(fill=tk.BOTH, expand=True)

        self.largest_tree = ttk.Treeview(
            table_wrap,
            columns=("rank", "name", "size", "path"),
            show="headings",
            selectmode="browse",
        )
        self.largest_tree.heading("rank", text="#")
        self.largest_tree.heading("name", text="File Name")
        self.largest_tree.heading("size", text="File Size")
        self.largest_tree.heading("path", text="File Path")
        self.largest_tree.column("rank", width=45, anchor=tk.CENTER)
        self.largest_tree.column("name", width=210, anchor=tk.W)
        self.largest_tree.column("size", width=110, anchor=tk.E)
        self.largest_tree.column("path", width=460, anchor=tk.W)

        ly_scroll = ttk.Scrollbar(
            table_wrap, orient=tk.VERTICAL, command=self.largest_tree.yview
        )
        lx_scroll = ttk.Scrollbar(
            table_wrap, orient=tk.HORIZONTAL, command=self.largest_tree.xview
        )
        self.largest_tree.configure(
            yscrollcommand=ly_scroll.set, xscrollcommand=lx_scroll.set
        )
        self.largest_tree.grid(row=0, column=0, sticky="nsew")
        ly_scroll.grid(row=0, column=1, sticky="ns")
        lx_scroll.grid(row=1, column=0, sticky="ew")
        table_wrap.rowconfigure(0, weight=1)
        table_wrap.columnconfigure(0, weight=1)

        self.largest_tree.bind("<Double-1>", self._on_largest_double_click)

    def _build_duplicates_tab(self):
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="Duplicate Files")

        ctrl_bar = ttk.Frame(tab)
        ctrl_bar.pack(fill=tk.X, pady=(0, 8))

        ttk.Button(
            ctrl_bar,
            text="Scan for Duplicates",
            style="Primary.TButton",
            command=self.start_duplicate_scan,
        ).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(
            ctrl_bar,
            textvariable=self.dup_summary_var,
            foreground="#374151",
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        ttk.Button(
            ctrl_bar,
            text="Open Containing Folder",
            command=self._open_selected_duplicate_folder,
        ).pack(side=tk.RIGHT)

        table_wrap = ttk.Frame(tab)
        table_wrap.pack(fill=tk.BOTH, expand=True)

        self.dup_tree = ttk.Treeview(
            table_wrap,
            columns=("group", "name", "size", "path"),
            show="headings",
            selectmode="browse",
        )
        self.dup_tree.heading("group", text="Duplicate Group")
        self.dup_tree.heading("name", text="File Name")
        self.dup_tree.heading("size", text="File Size")
        self.dup_tree.heading("path", text="File Path")
        self.dup_tree.column("group", width=110, anchor=tk.CENTER)
        self.dup_tree.column("name", width=200, anchor=tk.W)
        self.dup_tree.column("size", width=100, anchor=tk.E)
        self.dup_tree.column("path", width=420, anchor=tk.W)

        dy_scroll = ttk.Scrollbar(
            table_wrap, orient=tk.VERTICAL, command=self.dup_tree.yview
        )
        dx_scroll = ttk.Scrollbar(
            table_wrap, orient=tk.HORIZONTAL, command=self.dup_tree.xview
        )
        self.dup_tree.configure(
            yscrollcommand=dy_scroll.set, xscrollcommand=dx_scroll.set
        )
        self.dup_tree.grid(row=0, column=0, sticky="nsew")
        dy_scroll.grid(row=0, column=1, sticky="ns")
        dx_scroll.grid(row=1, column=0, sticky="ew")
        table_wrap.rowconfigure(0, weight=1)
        table_wrap.columnconfigure(0, weight=1)

        self.dup_tree.bind("<Double-1>", self._on_duplicate_double_click)

    def _build_sidebar(self, parent):
        sidebar = ttk.Frame(parent, width=290)
        sidebar.pack(side=tk.RIGHT, fill=tk.Y)
        sidebar.pack_propagate(False)

        # Disk Usage Card
        disk_box = ttk.LabelFrame(sidebar, text="Disk Usage Statistics", padding=10)
        disk_box.pack(fill=tk.X, pady=(0, 10))

        ttk.Label(
            disk_box, textvariable=self.disk_drive_var, font=("Segoe UI", 9, "bold")
        ).pack(anchor=tk.W, pady=(0, 4))
        ttk.Label(disk_box, textvariable=self.disk_total_var).pack(anchor=tk.W, pady=2)
        ttk.Label(disk_box, textvariable=self.disk_used_var).pack(anchor=tk.W, pady=2)
        ttk.Label(disk_box, textvariable=self.disk_free_var).pack(anchor=tk.W, pady=2)

        self.disk_progress = ttk.Progressbar(
            disk_box,
            orient=tk.HORIZONTAL,
            mode="determinate",
            maximum=100.0,
            variable=self.disk_progress_var,
        )
        self.disk_progress.pack(fill=tk.X, pady=(8, 4))

        ttk.Label(
            disk_box, textvariable=self.disk_pct_var, font=("Segoe UI", 9, "bold")
        ).pack(anchor=tk.W, pady=(0, 8))

        ttk.Button(
            disk_box,
            text="Refresh Disk Stats",
            command=self.refresh_disk_statistics,
        ).pack(fill=tk.X)

        # Scan Control Card
        task_box = ttk.LabelFrame(sidebar, text="Operation Control", padding=10)
        task_box.pack(fill=tk.X, pady=(0, 10))

        self.scan_progress = ttk.Progressbar(
            task_box, orient=tk.HORIZONTAL, mode="indeterminate"
        )
        self.scan_progress.pack(fill=tk.X, pady=(0, 8))

        self.cancel_btn = ttk.Button(
            task_box,
            text="Cancel Active Scan",
            command=self.cancel_active_task,
            state=tk.DISABLED,
        )
        self.cancel_btn.pack(fill=tk.X)

        # OS Permissions & Safety Card
        info_box = ttk.LabelFrame(sidebar, text="Permissions & OS Notes", padding=10)
        info_box.pack(fill=tk.BOTH, expand=True)

        info_text = (
            "Permissions Legend:\n"
            "• R = Read  |  W = Write  |  X = Execute\n"
            "• Uses os.access() for effective checks and os.stat() for mode bits.\n\n"
            "Platform Note:\n"
            "On Windows, os.access() checks basic attributes and does not represent "
            "every NTFS ACL rule.\n\n"
            "Safety Mode:\n"
            "Read-only analyzer. No files are modified, moved, or deleted."
        )
        ttk.Label(
            info_box,
            text=info_text,
            wraplength=255,
            justify=tk.LEFT,
            foreground="#374151",
        ).pack(anchor=tk.NW)

    def _build_status_bar(self):
        status_frame = ttk.Frame(self.root)
        status_frame.pack(fill=tk.X, side=tk.BOTTOM)

        ttk.Label(
            status_frame, textvariable=self.status_dir_var, style="Status.TLabel"
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(
            status_frame, textvariable=self.status_files_var, style="Status.TLabel"
        ).pack(side=tk.LEFT)
        ttk.Label(
            status_frame, textvariable=self.status_folders_var, style="Status.TLabel"
        ).pack(side=tk.LEFT)
        ttk.Label(
            status_frame, textvariable=self.status_search_var, style="Status.TLabel"
        ).pack(side=tk.LEFT)
        ttk.Label(
            status_frame, textvariable=self.status_op_var, style="Status.TLabel"
        ).pack(side=tk.RIGHT)

    # ------------------------------------------------------------------
    # Threading & UI Queue Polling
    # ------------------------------------------------------------------
    def _poll_ui_queue(self):
        """Process queued callbacks from background threads safely on the main thread."""
        try:
            while True:
                task_id, callback = self.ui_queue.get_nowait()
                if task_id is None or task_id == self.active_task_id:
                    callback()
        except queue.Empty:
            pass
        finally:
            self.root.after(80, self._poll_ui_queue)

    def _run_background_task(self, status_text, worker_fn, on_success):
        """Cancel any active scan and launch a new daemon thread safely."""
        self.cancel_active_task(silent=True)
        self.active_task_id += 1
        task_id = self.active_task_id
        cancel_event = threading.Event()
        self.active_cancel_event = cancel_event

        self.status_op_var.set(f"Status: {status_text}")
        self.cancel_btn.configure(state=tk.NORMAL)
        self.scan_progress.start(12)

        def _post_status(msg):
            self.ui_queue.put((task_id, lambda m=msg: self.status_op_var.set(m)))

        def _worker():
            try:
                result = worker_fn(cancel_event, _post_status)
                self.ui_queue.put(
                    (task_id, lambda: self._finish_background_task(on_success, result))
                )
            except Exception as exc:
                self.ui_queue.put(
                    (task_id, lambda e=exc: self._fail_background_task(e))
                )

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()

    def _finish_background_task(self, on_success, result):
        self.scan_progress.stop()
        self.cancel_btn.configure(state=tk.DISABLED)
        self.active_cancel_event = None
        on_success(result)

    def _fail_background_task(self, exc):
        self.scan_progress.stop()
        self.cancel_btn.configure(state=tk.DISABLED)
        self.active_cancel_event = None
        self.status_op_var.set("Status: Error occurred")
        messagebox.showerror("Operation Error", str(exc), parent=self.root)

    def cancel_active_task(self, silent=False):
        if self.active_cancel_event is not None:
            self.active_cancel_event.set()
            self.active_cancel_event = None
        self.scan_progress.stop()
        self.cancel_btn.configure(state=tk.DISABLED)
        if not silent:
            self.active_task_id += 1
            self.status_op_var.set("Status: Scan cancelled")

    # ------------------------------------------------------------------
    # Directory Browsing & Listing
    # ------------------------------------------------------------------
    def _ensure_directory_selected(self):
        if not self.current_directory or not is_valid_directory(self.current_directory):
            messagebox.showwarning(
                "No Directory Selected",
                "Please select a valid folder using 'Browse Folder' first.",
                parent=self.root,
            )
            return False
        return True

    def browse_directory(self):
        selected = filedialog.askdirectory(
            title="Select a Directory to Analyze",
            initialdir=self.current_directory or os.path.expanduser("~"),
            parent=self.root,
        )
        if not selected:
            return
        self.load_directory(os.path.normpath(selected))

    def load_directory(self, directory_path):
        if not is_valid_directory(directory_path):
            messagebox.showerror(
                "Invalid Directory",
                f"The selected directory does not exist or is inaccessible:\n{directory_path}",
                parent=self.root,
            )
            return

        self.cancel_active_task(silent=True)
        self.current_directory = directory_path
        self.path_var.set(directory_path)
        self.is_search_active = False

        try:
            entries, warnings = list_directory(directory_path)
        except PermissionError as exc:
            self.status_op_var.set("Status: Permission denied")
            messagebox.showerror(
                "Permission Denied",
                f"Cannot open directory due to insufficient permissions:\n{exc}",
                parent=self.root,
            )
            return
        except (FileNotFoundError, NotADirectoryError, OSError) as exc:
            self.status_op_var.set("Status: Failed to read directory")
            messagebox.showerror("Directory Read Error", str(exc), parent=self.root)
            return

        self.directory_entries = entries
        self.apply_sorting()
        self.refresh_disk_statistics()

        if not entries:
            self.explorer_banner_var.set(
                "This directory is empty (0 files and 0 folders)."
            )
        elif warnings:
            self.explorer_banner_var.set(
                f"Showing {len(entries)} item(s) ({len(warnings)} item(s) had access warnings)."
            )
        else:
            self.explorer_banner_var.set(
                f"Showing contents of: {directory_path}"
            )

        self.status_op_var.set("Status: Directory loaded")

    def refresh_current_directory(self):
        if not self._ensure_directory_selected():
            return
        self.load_directory(self.current_directory)

    def _populate_file_tree(self, entries):
        self.file_tree.delete(*self.file_tree.get_children())
        self.entry_by_iid.clear()

        file_count = 0
        folder_count = 0

        for idx, entry in enumerate(entries):
            iid = f"row_{idx}"
            tag = "folder" if entry.is_dir else "file"
            if entry.is_dir:
                folder_count += 1
            else:
                file_count += 1

            self.entry_by_iid[iid] = entry
            self.file_tree.insert(
                "",
                tk.END,
                iid=iid,
                tags=(tag,),
                values=(
                    entry.name,
                    entry.file_type,
                    entry.size_display,
                    entry.modified_display,
                    entry.created_display,
                    entry.permissions_display,
                    entry.path,
                ),
            )

        self._update_status_bar(file_count, folder_count, len(entries))

    def _update_status_bar(self, file_count, folder_count, total_shown):
        dir_display = self.current_directory or "None"
        if len(dir_display) > 55:
            dir_display = "..." + dir_display[-52:]
        self.status_dir_var.set(f"Directory: {dir_display}")
        self.status_files_var.set(f"Files: {file_count}")
        self.status_folders_var.set(f"Folders: {folder_count}")
        if self.is_search_active:
            self.status_search_var.set(f"Search Results: {total_shown}")
        else:
            self.status_search_var.set("Search Results: —")

    # ------------------------------------------------------------------
    # Sorting
    # ------------------------------------------------------------------
    def _on_heading_click(self, sort_field):
        if self.sort_by_var.get() == sort_field:
            new_order = (
                "Descending"
                if self.sort_order_var.get() == "Ascending"
                else "Ascending"
            )
            self.sort_order_var.set(new_order)
        else:
            self.sort_by_var.set(sort_field)
            self.sort_order_var.set("Ascending")
        self.apply_sorting()

    def apply_sorting(self):
        source = (
            self.displayed_entries
            if self.is_search_active
            else self.directory_entries
        )
        sorted_list = sort_entries(
            source,
            sort_by=self.sort_by_var.get(),
            ascending=(self.sort_order_var.get() == "Ascending"),
            folders_first=self.folders_first_var.get(),
        )
        self.displayed_entries = sorted_list
        self._populate_file_tree(sorted_list)

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------
    def start_search(self):
        if not self._ensure_directory_selected():
            return

        query = self.search_query_var.get().strip()
        ext = self.search_ext_var.get().strip()
        recursive = self.search_recursive_var.get()

        if not query and not ext:
            messagebox.showinfo(
                "Search Criteria Needed",
                "Enter a file name/keyword or file extension (e.g. .pdf) to search.",
                parent=self.root,
            )
            return

        self.notebook.select(0)
        target_dir = self.current_directory

        def _worker(cancel_event, post_status):
            def _progress(count):
                post_status(f"Status: Searching... ({count} items scanned)")

            return search_files(
                target_dir,
                query=query,
                extension=ext,
                recursive=recursive,
                include_folders=True,
                cancel_event=cancel_event,
                progress_callback=_progress,
            )

        def _on_done(result):
            matches, warnings = result
            self.is_search_active = True
            self.displayed_entries = matches
            self.apply_sorting()

            if not matches:
                self.explorer_banner_var.set(
                    f"No matching files or folders found for '{query or ext}'."
                )
            elif warnings:
                self.explorer_banner_var.set(
                    f"Search found {len(matches)} match(es) ({len(warnings)} folder/file warning(s))."
                )
            else:
                self.explorer_banner_var.set(
                    f"Search found {len(matches)} matching item(s) in {target_dir}."
                )
            self.status_op_var.set(f"Status: Search complete ({len(matches)} results)")

        self._run_background_task("Searching files...", _worker, _on_done)

    def clear_search(self):
        self.cancel_active_task(silent=True)
        self.search_query_var.set("")
        self.search_ext_var.set("")
        self.is_search_active = False

        if self.current_directory:
            self.apply_sorting()
            if not self.directory_entries:
                self.explorer_banner_var.set(
                    "This directory is empty (0 files and 0 folders)."
                )
            else:
                self.explorer_banner_var.set(
                    f"Showing contents of: {self.current_directory}"
                )
            self.status_op_var.set("Status: Search cleared")

    # ------------------------------------------------------------------
    # Disk Usage Statistics
    # ------------------------------------------------------------------
    def refresh_disk_statistics(self):
        target = self.current_directory or os.getcwd()
        try:
            stats = get_disk_usage(target)
            self.disk_drive_var.set(f"Detected Drive: {stats['drive']}")
            self.disk_total_var.set(f"Total Space: {stats['total_gb']:.2f} GB")
            self.disk_used_var.set(
                f"Used Space:  {stats['used_gb']:.2f} GB ({stats['used_percent']:.1f}%)"
            )
            self.disk_free_var.set(
                f"Free Space:  {stats['free_gb']:.2f} GB ({stats['free_percent']:.1f}%)"
            )
            self.disk_progress_var.set(stats["used_percent"])
            self.disk_pct_var.set(
                f"{stats['used_percent']:.1f}% Used  |  {stats['free_percent']:.1f}% Free"
            )
        except OSError as exc:
            messagebox.showerror(
                "Disk Usage Error",
                f"Could not read disk usage statistics:\n{exc}",
                parent=self.root,
            )

    # ------------------------------------------------------------------
    # Directory Size & File Type Analysis
    # ------------------------------------------------------------------
    def start_directory_size_analysis(self):
        if not self._ensure_directory_selected():
            return

        target_dir = self.current_directory

        def _worker(cancel_event, post_status):
            def _progress(file_count, total_bytes):
                post_status(
                    f"Status: Calculating size... ({file_count} files, {format_size(total_bytes)})"
                )

            return calculate_directory_size(
                target_dir, cancel_event=cancel_event, progress_callback=_progress
            )

        def _on_done(stats):
            self.dir_size_name_var.set(f"Directory Name: {stats['directory_name']}")
            self.dir_size_total_var.set(
                f"Total Size: {stats['total_size_display']} ({stats['total_bytes']:,} bytes)"
            )
            self.dir_size_files_var.set(f"Number of Files: {stats['file_count']:,}")
            self.dir_size_dirs_var.set(
                f"Number of Subdirectories: {stats['subdir_count']:,}"
            )
            if stats["warnings"]:
                self.dir_size_warn_var.set(
                    f"Note: {len(stats['warnings'])} inaccessible file(s)/folder(s) were skipped."
                )
            else:
                self.dir_size_warn_var.set("")

            self.status_op_var.set(
                "Status: Directory size calculation cancelled"
                if stats["cancelled"]
                else f"Status: Directory size = {stats['total_size_display']}"
            )

        self._run_background_task("Calculating directory size...", _worker, _on_done)

    def start_file_type_analysis(self):
        if not self._ensure_directory_selected():
            return

        target_dir = self.current_directory
        recursive = self.ftype_recursive_var.get()

        def _worker(cancel_event, _post_status):
            return analyze_file_types(
                target_dir, recursive=recursive, cancel_event=cancel_event
            )

        def _on_done(result):
            categories, _extensions, warnings = result
            self.last_file_type_counts = categories
            self.ftype_tree.delete(*self.ftype_tree.get_children())

            total_files = sum(categories.values())
            for cat, count in categories.items():
                pct = (count / total_files * 100.0) if total_files > 0 else 0.0
                self.ftype_tree.insert(
                    "", tk.END, values=(cat, count, f"{pct:.1f}%")
                )

            self._draw_file_type_chart()
            suffix = f" ({len(warnings)} skipped)" if warnings else ""
            self.status_op_var.set(
                f"Status: Analyzed {total_files} file(s) across {len(categories)} type(s){suffix}"
            )

        self._run_background_task("Analyzing file types...", _worker, _on_done)

    def _draw_file_type_chart(self):
        canvas = self.ftype_canvas
        canvas.delete("all")

        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width < 60 or height < 60:
            return

        if not self.last_file_type_counts:
            canvas.create_text(
                width // 2,
                height // 2,
                text="Click 'Analyze File Types' to display bar chart.",
                fill="#6B7280",
                font=("Segoe UI", 10),
            )
            return

        items = list(self.last_file_type_counts.items())[:10]
        max_count = max(count for _, count in items) or 1

        left_pad = 140
        right_pad = 55
        top_pad = 24
        bottom_pad = 16
        usable_w = max(40, width - left_pad - right_pad)
        usable_h = max(40, height - top_pad - bottom_pad)

        canvas.create_text(
            12,
            10,
            anchor=tk.NW,
            text="File Count by Category",
            fill="#111827",
            font=("Segoe UI", 9, "bold"),
        )

        slot_h = usable_h / len(items)
        bar_h = min(24, max(10, slot_h * 0.65))

        for idx, (category, count) in enumerate(items):
            y_center = top_pad + slot_h * idx + slot_h / 2
            y0 = y_center - bar_h / 2
            y1 = y_center + bar_h / 2
            bar_w = max(3, (count / max_count) * usable_w)
            color = self.CHART_COLORS[idx % len(self.CHART_COLORS)]

            canvas.create_text(
                left_pad - 8,
                y_center,
                anchor=tk.E,
                text=category,
                fill="#1F2937",
                font=("Segoe UI", 8),
            )
            canvas.create_rectangle(
                left_pad, y0, left_pad + bar_w, y1, fill=color, outline=""
            )
            canvas.create_text(
                left_pad + bar_w + 6,
                y_center,
                anchor=tk.W,
                text=str(count),
                fill="#111827",
                font=("Segoe UI", 8, "bold"),
            )

    # ------------------------------------------------------------------
    # Largest Files Analysis
    # ------------------------------------------------------------------
    def start_largest_files_scan(self):
        if not self._ensure_directory_selected():
            return

        try:
            top_n = int(self.top_n_var.get())
            if top_n < 1:
                raise ValueError
        except (tk.TclError, ValueError):
            messagebox.showwarning(
                "Invalid Count",
                "Please enter a valid positive number of files to display.",
                parent=self.root,
            )
            return

        target_dir = self.current_directory

        def _worker(cancel_event, _post_status):
            return find_largest_files(
                target_dir, top_n=top_n, cancel_event=cancel_event
            )

        def _on_done(result):
            entries, warnings = result
            self.largest_tree.delete(*self.largest_tree.get_children())
            self.largest_by_iid.clear()

            for idx, entry in enumerate(entries, start=1):
                iid = f"lg_{idx}"
                self.largest_by_iid[iid] = entry
                self.largest_tree.insert(
                    "",
                    tk.END,
                    iid=iid,
                    values=(idx, entry.name, entry.size_display, entry.path),
                )

            warn_note = f" ({len(warnings)} skipped)" if warnings else ""
            self.status_op_var.set(
                f"Status: Listed top {len(entries)} largest file(s){warn_note}"
            )

        self._run_background_task("Scanning largest files...", _worker, _on_done)

    # ------------------------------------------------------------------
    # Duplicate File Detection
    # ------------------------------------------------------------------
    def start_duplicate_scan(self):
        if not self._ensure_directory_selected():
            return

        target_dir = self.current_directory

        def _worker(cancel_event, post_status):
            def _progress(hashed, total):
                post_status(f"Status: Hashing candidate files... ({hashed}/{total})")

            return find_duplicates(
                target_dir, cancel_event=cancel_event, progress_callback=_progress
            )

        def _on_done(result):
            rows, summary, warnings = result
            self.dup_tree.delete(*self.dup_tree.get_children())
            self.duplicate_by_iid.clear()

            for idx, row in enumerate(rows):
                iid = f"dup_{idx}"
                self.duplicate_by_iid[iid] = row
                self.dup_tree.insert(
                    "",
                    tk.END,
                    iid=iid,
                    values=(
                        row["group"],
                        row["name"],
                        row["size_display"],
                        row["path"],
                    ),
                )

            if summary["total_groups"] == 0:
                self.dup_summary_var.set(
                    f"No duplicate files found across {summary['total_files_scanned']:,} scanned files."
                )
            else:
                self.dup_summary_var.set(
                    f"Found {summary['total_groups']} duplicate group(s) "
                    f"({summary['total_duplicate_files']} files, "
                    f"redundant space: {summary['wasted_display']})."
                )

            warn_note = f" ({len(warnings)} skipped)" if warnings else ""
            self.status_op_var.set(
                f"Status: Duplicate scan complete{warn_note}"
            )

        self._run_background_task("Scanning for duplicate files...", _worker, _on_done)

    # ------------------------------------------------------------------
    # CSV Report Export
    # ------------------------------------------------------------------
    def export_csv_report(self):
        if not self.displayed_entries:
            messagebox.showinfo(
                "Nothing to Export",
                "There are no file entries in the current table to export.",
                parent=self.root,
            )
            return

        save_path = filedialog.asksaveasfilename(
            title="Export File Analysis Report",
            defaultextension=".csv",
            filetypes=[("CSV Files", "*.csv"), ("All Files", "*.*")],
            initialfile="file_system_report.csv",
            parent=self.root,
        )
        if not save_path:
            return

        try:
            row_count = export_entries_to_csv(self.displayed_entries, save_path)
            self.status_op_var.set(f"Status: Exported {row_count} rows to CSV")
            messagebox.showinfo(
                "Export Successful",
                f"Successfully exported {row_count} record(s) to:\n{save_path}",
                parent=self.root,
            )
        except OSError as exc:
            messagebox.showerror(
                "Export Failed",
                f"Unable to write CSV report:\n{exc}",
                parent=self.root,
            )

    # ------------------------------------------------------------------
    # Details Window & File Explorer Integration
    # ------------------------------------------------------------------
    def _on_file_double_click(self, _event):
        selected = self.file_tree.selection()
        if not selected:
            return
        entry = self.entry_by_iid.get(selected[0])
        if entry:
            FileDetailsWindow(self.root, entry)

    def _inspect_selected_explorer_item(self):
        selected = self.file_tree.selection()
        if not selected:
            messagebox.showinfo(
                "Select an Item", "Please select a file or folder first.", parent=self.root
            )
            return
        entry = self.entry_by_iid.get(selected[0])
        if entry:
            FileDetailsWindow(self.root, entry)

    def _open_selected_explorer_item(self):
        selected = self.file_tree.selection()
        if not selected:
            messagebox.showinfo(
                "Select an Item", "Please select a file or folder first.", parent=self.root
            )
            return
        entry = self.entry_by_iid.get(selected[0])
        if entry:
            self._open_path_safely(entry.path)

    def _on_largest_double_click(self, _event):
        selected = self.largest_tree.selection()
        if not selected:
            return
        entry = self.largest_by_iid.get(selected[0])
        if entry:
            FileDetailsWindow(self.root, entry)

    def _open_selected_largest_folder(self):
        selected = self.largest_tree.selection()
        if not selected:
            messagebox.showinfo(
                "Select a File", "Please select a file from the Largest Files table.", parent=self.root
            )
            return
        entry = self.largest_by_iid.get(selected[0])
        if entry:
            self._open_path_safely(entry.path)

    def _on_duplicate_double_click(self, _event):
        selected = self.dup_tree.selection()
        if not selected:
            return
        row = self.duplicate_by_iid.get(selected[0])
        if row:
            try:
                entry = get_file_metadata(row["path"], is_dir_hint=False)
                FileDetailsWindow(self.root, entry)
            except OSError as exc:
                messagebox.showerror("File Error", str(exc), parent=self.root)

    def _open_selected_duplicate_folder(self):
        selected = self.dup_tree.selection()
        if not selected:
            messagebox.showinfo(
                "Select a File", "Please select a file from the Duplicate Files table.", parent=self.root
            )
            return
        row = self.duplicate_by_iid.get(selected[0])
        if row:
            self._open_path_safely(row["path"])

    def _open_path_safely(self, target_path):
        try:
            open_in_file_explorer(target_path)
        except Exception as exc:
            messagebox.showerror("Open Folder Error", str(exc), parent=self.root)
