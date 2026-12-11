# File System Analyzer – Operating System Mini Project

## 1. Project Introduction

**File System Analyzer** is a read-only desktop application built with Python 3 and Tkinter (`tkinter.ttk`). Designed as an Operating System (OS) mini project, it lets users explore directories, inspect detailed file metadata and permissions, search and sort files, measure recursive directory sizes, find largest files, detect duplicate files using cryptographic hashing, analyze file type distributions, inspect disk space usage, and export reports to CSV.

All analysis operations are strictly **read-only**—the application never modifies, moves, renames, or deletes files, and never scans the entire system drive automatically.

---

## 2. Objectives

- Demonstrate core Operating System file-system concepts through a practical desktop tool.
- Interact directly with OS-level APIs (`os`, `pathlib`, `stat`, `shutil`) in Python.
- Keep the GUI responsive during heavy directory traversal using `threading` and a thread-safe `queue.Queue`.
- Provide clean, modular, beginner-friendly Python code separating GUI presentation from OS analysis logic.
- Handle real-world OS errors (`PermissionError`, `FileNotFoundError`, broken symlinks, inaccessible folders) gracefully.

---

## 3. Features

1. **Browse Directory**: Select any folder interactively using `tkinter.filedialog.askdirectory()`.
2. **File & Directory Listing**: Displays folders separately from files with Name, Type, Size, Modified Date, Created Date, Permissions, and Full Path, plus Refresh and empty-directory handling.
3. **File Metadata Analysis**: Extracts size (formatted in Bytes, KB, MB, GB), modification time, creation time (where supported by the OS), access time, and extension details via `os.stat()` and `pathlib`.
4. **File Permissions Inspection**: Checks effective Read, Write, and Execute permissions via `os.access()` and inspects file mode bits via `os.stat()` / `stat.filemode()`, clearly explaining Windows vs. Linux differences.
5. **Recursive File Search**: Case-insensitive partial name search and extension filtering (e.g., `.pdf`, `.txt`) powered by `os.walk()` in a background thread with a **Clear Search** reset button.
6. **File Sorting**: Immediate sorting by Name, File Size (true numeric byte values), Modification Date, or File Type in Ascending or Descending order while keeping folders consistently separated.
7. **Disk Usage Statistics**: Detects the drive/mount root of the selected folder and displays Total, Used, and Free space in GB along with usage percentages and a visual progress bar using `shutil.disk_usage()`.
8. **Directory Size Analysis**: Recursively computes total directory size, file count, and subdirectory count safely without following symlink loops.
9. **Largest Files Analysis**: Identifies the Top N largest files (default 10, user-configurable) and lets the user open any file's containing folder in the OS File Explorer.
10. **Duplicate File Detection**: Read-only SHA-256 duplicate finder that groups files by size first, ignores unique sizes, hashes matching-size candidates with `hashlib`, and displays duplicate groups.
11. **File Type Analysis**: Categorizes files by extension (PDF, Images, Text, Python, Code, Archives, etc.), displays counts in a table, and draws a bar chart using a pure Tkinter `Canvas`.
12. **Export CSV Report**: Exports the current table view (`File Name`, `File Type`, `File Size`, `Modified Date`, `Permissions`, `File Path`) using Python's `csv` module.
13. **File Details Window**: Double-clicking any entry opens a dedicated window showing full metadata, timestamps, permissions breakdown, and an **Open Containing Folder** button.
14. **Live Status Bar**: Displays Selected Directory, File Count, Folder Count, Search Results Count, and Current Operation Status.

---

## 4. Technology Stack

- **Language**: Python 3 (standard library only; zero external dependencies)
- **GUI Framework**: `tkinter` and `tkinter.ttk`
- **File System & Metadata**: `os`, `pathlib`, `stat`
- **Disk Usage**: `shutil`
- **Date & Time**: `datetime`
- **Content Hashing**: `hashlib` (SHA-256)
- **Report Export**: `csv`
- **Concurrency**: `threading` and `queue`

---

## 5. Project Folder Structure

```text
FileSystemAnalyzer/
│
├── main.py                  # Tkinter desktop entry point and event loop startup
├── gui.py                   # Tkinter/ttk desktop interface and Details window
├── web_server.py            # Localhost HTTP server (http.server) for the Web UI
├── web/                     # HTML, CSS, and JavaScript frontend for browser mode
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── file_operations.py       # Directory listing, os.stat() metadata, file type stats
├── search.py                # Recursive & non-recursive file search (os.walk)
├── sorting.py               # Numeric and metadata-based sorting with folder grouping
├── disk_analysis.py         # shutil.disk_usage(), directory size, largest files
├── permissions.py           # os.access() and os.stat() permission analysis
├── duplicate_detection.py   # Read-only size grouping + SHA-256 duplicate detection
├── report_generator.py      # CSV export utility using csv.writer
├── utils.py                 # Size/date formatting, type mapping, explorer launcher
├── requirements.txt         # Standard library notes (no external installs needed)
├── README.md                # Project documentation
└── screenshots/             # Application screenshots folder
```

---

## 6. Installation Instructions

1. Ensure **Python 3.10+** (with Tkinter enabled, included by default on Windows Python installers) is installed:
   ```bash
   python --version
   ```
2. Navigate into the `FileSystemAnalyzer` directory:
   ```bash
   cd FileSystemAnalyzer
   ```
3. *(Optional)* Inspect `requirements.txt`—no `pip install` packages are required because the entire project uses Python's standard library.

---

## 7. How to Run the Project

### Option A: Desktop GUI (Tkinter)
```bash
python main.py
```

### Option B: Browser Web UI (Local HTTP Server)
```bash
python web_server.py --open
```
This starts a zero-dependency local server at `http://127.0.0.1:8765/` using Python's built-in `http.server`.

1. Click **Browse Folder** and pick any directory you want to analyze.
2. Explore files in the **File Explorer & Metadata** tab; double-click any item to view full metadata and permissions.
3. Use the **File Search** bar to search recursively by keyword or extension, and **Clear Search** to return to the directory listing.
4. Switch to **Directory Size & File Types**, **Largest Files**, or **Duplicate Files** tabs to run deeper read-only analyses.
5. Click **Export CSV** to save the current table as a CSV report.

---

## 8. Screenshots

Screenshots captured from the running application can be placed inside the `screenshots/` directory:

- `screenshots/main_explorer.png` – Main File Explorer, Disk Usage panel, and Status Bar
- `screenshots/file_details.png` – File Details & Permissions inspection window
- `screenshots/analysis_charts.png` – Directory Size and File Type Bar Chart view

---

## 9. Operating System Concepts Demonstrated

| Feature | Operating System Concept | Implementation API / Mechanism |
| :--- | :--- | :--- |
| **Directory Listing** | Directory Traversal & File System Hierarchy | `os.scandir()` reads directory entries efficiently from the OS kernel |
| **File Metadata** | Inode / MFT Metadata Attributes | `os.stat()` retrieves byte size, timestamps (`mtime`, `atime`, `birthtime`), and file mode |
| **Permissions Analysis** | Access Control & Mode Bits | `os.access()` tests effective R/W/X rights; `stat.filemode()` decodes mode bits (with Windows ACL vs. POSIX differences noted) |
| **Recursive Search & Dir Size** | Tree Traversal & Symlink Safety | `os.walk(..., followlinks=False)` traverses subtrees while preventing symlink cycle recursion |
| **Disk Usage Statistics** | Volume / Partition Space Management | `shutil.disk_usage()` queries total, used, and free blocks for the mounted drive (`C:\`, `D:\`, `/`) |
| **Duplicate Detection** | Content Hashing & I/O Optimization | Filters by file size first to minimize disk I/O, then streams chunks into `hashlib.sha256()` |
| **Responsive Scans** | Multithreading & Event Synchronization | `threading.Thread` + `threading.Event` + `queue.Queue` decouple blocking disk I/O from the GUI event loop |
| **Open in Explorer** | Process Creation / IPC with OS Shell | `subprocess.Popen` / `os.startfile` invokes `explorer`, `open`, or `xdg-open` |

---

## 10. Future Scope

- Visualizing directory tree sizes using an interactive treemap or sunburst chart.
- Exporting reports in JSON or HTML format with summary charts.
- Adding regex and date-range filters to the search panel.
- Adding Windows-specific NTFS ACL inspection (`icacls` / `pywin32`) as an optional extension.
- Comparing two directories side by side for differences.
