"""
web_server.py
Zero-dependency localhost HTTP server for File System Analyzer using Python's
built-in http.server module. Reuses all existing read-only OS analysis modules
while keeping the Tkinter desktop application completely intact.
"""

import argparse
import csv
from dataclasses import asdict
import io
import json
import mimetypes
import os
import posixpath
import string
import sys
import threading
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse
import webbrowser

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from disk_analysis import (
    analyze_folder_storage,
    calculate_directory_size,
    find_largest_files,
    find_largest_files_detailed,
    get_available_drives,
    get_disk_usage,
    run_full_storage_analysis,
)
from duplicate_detection import find_duplicates
from file_operations import (
    analyze_file_types,
    analyze_storage_categories,
    get_file_metadata,
    list_directory,
)
from report_generator import CSV_HEADERS, rows_to_csv_bytes
from search import search_files
from sorting import SORT_OPTIONS, sort_entries
from utils import format_size, is_valid_directory, open_in_file_explorer

WEB_DIR = os.path.join(APP_DIR, "web")
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765


class ScanJobManager:
    """Thread-safe manager for long-running OS storage scans with progress & cancellation."""

    def __init__(self, max_jobs=20):
        self._lock = threading.Lock()
        self._jobs = {}
        self._order = []
        self._max_jobs = max_jobs

    def start_job(self, job_type, target_fn):
        job_id = uuid.uuid4().hex[:12]
        cancel_event = threading.Event()
        started_at = time.monotonic()

        job = {
            "job_id": job_id,
            "type": job_type,
            "status": "running",
            "cancel_event": cancel_event,
            "started_at": started_at,
            "progress": {
                "phase": "Starting scan...",
                "files_scanned": 0,
                "dirs_scanned": 0,
                "bytes_scanned": 0,
                "bytes_scanned_display": "0 Bytes",
                "hashed_files": 0,
                "total_candidates": 0,
                "current_item": "",
                "elapsed_seconds": 0.0,
            },
            "result": None,
            "error": None,
        }

        with self._lock:
            self._jobs[job_id] = job
            self._order.append(job_id)
            while len(self._order) > self._max_jobs:
                old_id = self._order.pop(0)
                if old_id in self._jobs and self._jobs[old_id]["status"] != "running":
                    del self._jobs[old_id]

        def _update_progress(updates):
            with self._lock:
                if job_id not in self._jobs:
                    return
                j = self._jobs[job_id]
                j["progress"].update(updates)
                j["progress"]["elapsed_seconds"] = round(
                    time.monotonic() - j["started_at"], 2
                )

        def _runner():
            try:
                result = target_fn(cancel_event, _update_progress)
                with self._lock:
                    if job_id in self._jobs:
                        j = self._jobs[job_id]
                        j["result"] = result
                        j["status"] = "cancelled" if cancel_event.is_set() else "completed"
                        j["progress"]["elapsed_seconds"] = round(
                            time.monotonic() - j["started_at"], 2
                        )
            except Exception as exc:
                with self._lock:
                    if job_id in self._jobs:
                        j = self._jobs[job_id]
                        j["status"] = "error"
                        j["error"] = str(exc)
                        j["progress"]["elapsed_seconds"] = round(
                            time.monotonic() - j["started_at"], 2
                        )

        t = threading.Thread(target=_runner, daemon=True)
        t.start()
        return job_id

    def get_status(self, job_id):
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            progress_copy = dict(job["progress"])
            if job["status"] == "running":
                progress_copy["elapsed_seconds"] = round(
                    time.monotonic() - job["started_at"], 2
                )
            return {
                "job_id": job["job_id"],
                "type": job["type"],
                "status": job["status"],
                "progress": progress_copy,
                "result": job["result"],
                "error": job["error"],
            }

    def cancel_job(self, job_id):
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return False
            job["cancel_event"].set()
            job["progress"]["phase"] = "Cancelling scan..."
            return True


JOB_MANAGER = ScanJobManager()


def _entry_to_dict(entry):
    """Convert a FileEntry dataclass to a JSON-serializable dictionary."""
    return asdict(entry)


def _parse_bool(value, default=False):
    if value is None:
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _get_quick_locations():
    """Return existing drive roots and common user folders for quick navigation."""
    locations = []
    home = os.path.expanduser("~")
    candidates = [
        ("Project Folder", APP_DIR),
        ("Home", home),
        ("Desktop", os.path.join(home, "Desktop")),
        ("Documents", os.path.join(home, "Documents")),
        ("Downloads", os.path.join(home, "Downloads")),
    ]
    seen = set()
    for label, path in candidates:
        norm = os.path.normpath(path)
        if norm not in seen and is_valid_directory(norm):
            seen.add(norm)
            locations.append({"label": label, "path": norm})

    if os.name == "nt":
        for letter in string.ascii_uppercase:
            drive = f"{letter}:\\"
            if drive not in seen and os.path.exists(drive):
                seen.add(drive)
                locations.append({"label": f"Drive {letter}:", "path": drive})
    else:
        if "/" not in seen and os.path.isdir("/"):
            locations.append({"label": "Root (/)", "path": "/"})

    return locations


def _list_subdirectories(path):
    """List immediate accessible subdirectories of `path` for the web folder picker."""
    target = os.path.normpath(path) if path else APP_DIR
    if not is_valid_directory(target):
        raise FileNotFoundError(f"Directory does not exist or is inaccessible: {target}")

    parent = os.path.dirname(target)
    if parent == target:
        parent = ""

    subdirs = []
    warnings = []
    with os.scandir(target) as it:
        for entry in it:
            try:
                if entry.is_dir(follow_symlinks=False):
                    subdirs.append({"name": entry.name, "path": entry.path})
            except OSError as exc:
                warnings.append(f"Skipped '{entry.name}': {exc}")

    subdirs.sort(key=lambda item: item["name"].lower())
    return {
        "current_path": target,
        "parent_path": parent,
        "subdirectories": subdirs,
        "warnings": warnings,
    }


def _build_csv_bytes(entries):
    """Serialize FileEntry objects to UTF-8 BOM CSV bytes matching report_generator."""
    rows = [
        [
            entry.name,
            entry.file_type,
            entry.size_display,
            entry.modified_display,
            entry.permissions_display,
            entry.path,
        ]
        for entry in entries
    ]
    return rows_to_csv_bytes(CSV_HEADERS, rows)


class FileSystemAnalyzerRequestHandler(BaseHTTPRequestHandler):
    """HTTP request handler serving the static web UI and read-only analysis APIs."""

    server_version = "FileSystemAnalyzerHTTP/1.0"

    def log_message(self, format, *args):
        # Keep console output clean while still allowing errors via log_error
        pass

    def _send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, status, message):
        self._send_json(status, {"error": str(message)})

    def _read_json_body(self):
        length_hdr = self.headers.get("Content-Length", "0")
        try:
            length = int(length_hdr)
        except ValueError:
            raise ValueError("Invalid Content-Length header.")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid JSON request body: {exc}")

    def _serve_static(self, req_path):
        clean_path = unquote(req_path)
        if clean_path in ("/", ""):
            rel_path = "index.html"
        else:
            rel_path = clean_path.lstrip("/")

        normalized = posixpath.normpath(rel_path)
        if normalized.startswith("..") or normalized.startswith("/"):
            self._send_error_json(HTTPStatus.FORBIDDEN, "Access denied.")
            return

        full_path = os.path.abspath(os.path.join(WEB_DIR, normalized))
        web_root = os.path.abspath(WEB_DIR)
        if not full_path.startswith(web_root + os.sep) and full_path != web_root:
            self._send_error_json(HTTPStatus.FORBIDDEN, "Access denied.")
            return

        if not os.path.isfile(full_path):
            self._send_error_json(HTTPStatus.NOT_FOUND, "File not found.")
            return

        ctype, _ = mimetypes.guess_type(full_path)
        if not ctype:
            ctype = "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype = f"{ctype}; charset=utf-8"

        with open(full_path, "rb") as f:
            data = f.read()

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _get_param(self, qs, name, default=""):
        vals = qs.get(name)
        if not vals:
            return default
        return vals[0]

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query, keep_blank_values=True)

        if not path.startswith("/api/"):
            self._serve_static(path)
            return

        try:
            if path == "/api/health":
                self._send_json(HTTPStatus.OK, {"status": "ok"})
                return

            if path == "/api/default-dir":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "default_path": APP_DIR,
                        "quick_locations": _get_quick_locations(),
                        "sort_options": list(SORT_OPTIONS),
                    },
                )
                return

            if path == "/api/subdirs":
                target = self._get_param(qs, "path", APP_DIR)
                self._send_json(HTTPStatus.OK, _list_subdirectories(target))
                return

            if path == "/api/list":
                target = self._get_param(qs, "path", "")
                if not target or not is_valid_directory(target):
                    self._send_error_json(
                        HTTPStatus.BAD_REQUEST,
                        f"Invalid or inaccessible directory: {target}",
                    )
                    return

                sort_by = self._get_param(qs, "sort_by", "Name")
                ascending = _parse_bool(self._get_param(qs, "ascending", "true"), True)
                folders_first = _parse_bool(
                    self._get_param(qs, "folders_first", "true"), True
                )

                entries, warnings = list_directory(target)
                sorted_entries = sort_entries(
                    entries,
                    sort_by=sort_by,
                    ascending=ascending,
                    folders_first=folders_first,
                )
                disk = get_disk_usage(target)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "directory": os.path.normpath(target),
                        "entries": [_entry_to_dict(e) for e in sorted_entries],
                        "warnings": warnings,
                        "disk": disk,
                    },
                )
                return

            if path == "/api/search":
                target = self._get_param(qs, "path", "")
                if not target or not is_valid_directory(target):
                    self._send_error_json(
                        HTTPStatus.BAD_REQUEST,
                        f"Invalid or inaccessible directory: {target}",
                    )
                    return

                query = self._get_param(qs, "query", "").strip()
                ext = self._get_param(qs, "ext", "").strip()
                if not query and not ext:
                    self._send_error_json(
                        HTTPStatus.BAD_REQUEST,
                        "Enter a keyword or file extension to search.",
                    )
                    return

                recursive = _parse_bool(self._get_param(qs, "recursive", "true"), True)
                sort_by = self._get_param(qs, "sort_by", "Name")
                ascending = _parse_bool(self._get_param(qs, "ascending", "true"), True)
                folders_first = _parse_bool(
                    self._get_param(qs, "folders_first", "true"), True
                )

                matches, warnings = search_files(
                    target,
                    query=query,
                    extension=ext,
                    recursive=recursive,
                    include_folders=True,
                )
                sorted_matches = sort_entries(
                    matches,
                    sort_by=sort_by,
                    ascending=ascending,
                    folders_first=folders_first,
                )
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "directory": os.path.normpath(target),
                        "entries": [_entry_to_dict(e) for e in sorted_matches],
                        "warnings": warnings,
                    },
                )
                return

            if path == "/api/metadata":
                target = self._get_param(qs, "path", "")
                if not target or not os.path.exists(target):
                    self._send_error_json(
                        HTTPStatus.NOT_FOUND, f"Path does not exist: {target}"
                    )
                    return
                entry = get_file_metadata(target)
                self._send_json(HTTPStatus.OK, {"entry": _entry_to_dict(entry)})
                return

            if path == "/api/disk-usage":
                target = self._get_param(qs, "path", APP_DIR)
                if not os.path.exists(target):
                    target = APP_DIR
                self._send_json(HTTPStatus.OK, {"disk": get_disk_usage(target)})
                return

            if path == "/api/dir-size":
                target = self._get_param(qs, "path", "")
                if not target or not is_valid_directory(target):
                    self._send_error_json(
                        HTTPStatus.BAD_REQUEST,
                        f"Invalid or inaccessible directory: {target}",
                    )
                    return
                stats = calculate_directory_size(target)
                self._send_json(HTTPStatus.OK, {"stats": stats})
                return

            if path == "/api/file-types":
                target = self._get_param(qs, "path", "")
                if not target or not is_valid_directory(target):
                    self._send_error_json(
                        HTTPStatus.BAD_REQUEST,
                        f"Invalid or inaccessible directory: {target}",
                    )
                    return
                recursive = _parse_bool(
                    self._get_param(qs, "recursive", "false"), False
                )
                categories, extensions, warnings = analyze_file_types(
                    target, recursive=recursive
                )
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "categories": [
                            {"category": k, "count": v} for k, v in categories.items()
                        ],
                        "extensions": [
                            {"extension": k, "count": v} for k, v in extensions.items()
                        ],
                        "warnings": warnings,
                    },
                )
                return

            if path == "/api/largest-files":
                scope = self._get_param(qs, "scope", "folder").lower()
                target = self._get_param(qs, "path", "")
                try:
                    top_n = int(self._get_param(qs, "top_n", "20"))
                    if top_n < 1:
                        raise ValueError
                except ValueError:
                    self._send_error_json(
                        HTTPStatus.BAD_REQUEST, "top_n must be a positive integer."
                    )
                    return

                if scope == "pc":
                    drives = get_available_drives()
                    entries, stats = find_largest_files_detailed(
                        drives, top_n=min(top_n, 200)
                    )
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "entries": [_entry_to_dict(e) for e in entries],
                            "stats": stats,
                            "warnings": stats["warnings"],
                        },
                    )
                    return

                if not target or not is_valid_directory(target):
                    self._send_error_json(
                        HTTPStatus.BAD_REQUEST,
                        f"Invalid or inaccessible directory: {target}",
                    )
                    return

                entries, stats = find_largest_files_detailed(
                    target, top_n=min(top_n, 200)
                )
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "entries": [_entry_to_dict(e) for e in entries],
                        "stats": stats,
                        "warnings": stats["warnings"],
                    },
                )
                return

            if path == "/api/duplicates":
                target = self._get_param(qs, "path", "")
                if not target or not is_valid_directory(target):
                    self._send_error_json(
                        HTTPStatus.BAD_REQUEST,
                        f"Invalid or inaccessible directory: {target}",
                    )
                    return
                exclude_empty = _parse_bool(
                    self._get_param(qs, "exclude_empty", "false"), False
                )
                rows, summary, warnings = find_duplicates(
                    target, exclude_empty=exclude_empty
                )
                self._send_json(
                    HTTPStatus.OK,
                    {"rows": rows, "summary": summary, "warnings": warnings},
                )
                return

            if path == "/api/drives":
                drives = get_available_drives()
                drive_stats = []
                for drv in drives:
                    try:
                        drive_stats.append(get_disk_usage(drv))
                    except OSError:
                        pass
                self._send_json(
                    HTTPStatus.OK, {"drives": drives, "disk_stats": drive_stats}
                )
                return

            if path == "/api/folder-storage":
                target = self._get_param(qs, "path", "")
                if not target or not is_valid_directory(target):
                    self._send_error_json(
                        HTTPStatus.BAD_REQUEST,
                        f"Invalid or inaccessible directory: {target}",
                    )
                    return
                self._send_json(HTTPStatus.OK, analyze_folder_storage(target))
                return

            if path == "/api/storage-categories":
                target = self._get_param(qs, "path", "")
                if not target or not is_valid_directory(target):
                    self._send_error_json(
                        HTTPStatus.BAD_REQUEST,
                        f"Invalid or inaccessible directory: {target}",
                    )
                    return
                recursive = _parse_bool(
                    self._get_param(qs, "recursive", "true"), True
                )
                self._send_json(
                    HTTPStatus.OK,
                    analyze_storage_categories(target, recursive=recursive),
                )
                return

            if path == "/api/storage-dashboard":
                target = self._get_param(qs, "path", "")
                if not target or not is_valid_directory(target):
                    self._send_error_json(
                        HTTPStatus.BAD_REQUEST,
                        f"Invalid or inaccessible directory: {target}",
                    )
                    return
                try:
                    top_n = min(max(1, int(self._get_param(qs, "top_n", "20"))), 200)
                except ValueError:
                    top_n = 20
                exclude_empty = _parse_bool(
                    self._get_param(qs, "exclude_empty", "true"), True
                )
                self._send_json(
                    HTTPStatus.OK,
                    run_full_storage_analysis(
                        target,
                        top_n=top_n,
                        include_duplicates=True,
                        exclude_empty_duplicates=exclude_empty,
                    ),
                )
                return

            if path == "/api/jobs/status":
                job_id = self._get_param(qs, "job_id", "").strip()
                if not job_id:
                    self._send_error_json(HTTPStatus.BAD_REQUEST, "job_id is required.")
                    return
                status_data = JOB_MANAGER.get_status(job_id)
                if not status_data:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "Scan job not found.")
                    return
                self._send_json(HTTPStatus.OK, status_data)
                return

            if path == "/api/export-csv":
                report_type = self._get_param(qs, "report_type", "explorer").strip().lower()
                target = self._get_param(qs, "path", "")
                if report_type != "largest_pc":
                    if not target or not is_valid_directory(target):
                        self._send_error_json(
                            HTTPStatus.BAD_REQUEST,
                            f"Invalid or inaccessible directory: {target}",
                        )
                        return

                filename = "file_system_report.csv"
                if report_type == "largest" or report_type == "largest_pc":
                    top_n = min(max(1, int(self._get_param(qs, "top_n", "20") or 20)), 200)
                    roots = get_available_drives() if report_type == "largest_pc" else target
                    entries, _ = find_largest_files_detailed(roots, top_n=top_n)
                    csv_bytes = rows_to_csv_bytes(
                        ["Rank", "File Name", "File Type", "File Size", "Bytes", "Modified Date", "File Path"],
                        [
                            [idx, e.name, e.file_type, e.size_display, e.size_bytes, e.modified_display, e.path]
                            for idx, e in enumerate(entries, start=1)
                        ],
                    )
                    filename = "largest_files_report.csv"
                elif report_type == "duplicates":
                    exclude_empty = _parse_bool(self._get_param(qs, "exclude_empty", "true"), True)
                    dup_rows, _, _ = find_duplicates(target, exclude_empty=exclude_empty)
                    csv_bytes = rows_to_csv_bytes(
                        ["Group", "SHA-256", "File Name", "File Size", "Potential Group Savings", "File Path"],
                        [
                            [r["group"], r["hash"], r["name"], r["size_display"], r["group_savings_display"], r["path"]]
                            for r in dup_rows
                        ],
                    )
                    filename = "duplicate_files_report.csv"
                elif report_type == "folders":
                    fdata = analyze_folder_storage(target)
                    csv_bytes = rows_to_csv_bytes(
                        ["Rank", "Folder Name", "Total Size", "Bytes", "Share %", "Files", "Subfolders", "Folder Path"],
                        [
                            [idx, f["name"], f["size_display"], f["total_bytes"], f"{f['percent']:.2f}%", f["file_count"], f["subdir_count"], f["path"]]
                            for idx, f in enumerate(fdata["folders"], start=1)
                        ],
                    )
                    filename = "folder_storage_report.csv"
                elif report_type == "categories":
                    recursive = _parse_bool(self._get_param(qs, "recursive", "true"), True)
                    cdata = analyze_storage_categories(target, recursive=recursive)
                    csv_bytes = rows_to_csv_bytes(
                        ["Category", "File Count", "Count Share %", "Total Storage Used", "Bytes", "Storage Share %"],
                        [
                            [c["category"], c["count"], f"{c['count_percent']:.2f}%", c["size_display"], c["total_bytes"], f"{c['size_percent']:.2f}%"]
                            for c in cdata["categories"]
                        ],
                    )
                    filename = "file_type_statistics_report.csv"
                else:
                    is_search = _parse_bool(
                        self._get_param(qs, "is_search", "false"), False
                    )
                    query = self._get_param(qs, "query", "").strip()
                    ext = self._get_param(qs, "ext", "").strip()
                    recursive = _parse_bool(self._get_param(qs, "recursive", "true"), True)
                    sort_by = self._get_param(qs, "sort_by", "Name")
                    ascending = _parse_bool(self._get_param(qs, "ascending", "true"), True)
                    folders_first = _parse_bool(
                        self._get_param(qs, "folders_first", "true"), True
                    )

                    if is_search and (query or ext):
                        entries, _ = search_files(
                            target,
                            query=query,
                            extension=ext,
                            recursive=recursive,
                            include_folders=True,
                        )
                    else:
                        entries, _ = list_directory(target)

                    sorted_entries = sort_entries(
                        entries,
                        sort_by=sort_by,
                        ascending=ascending,
                        folders_first=folders_first,
                    )
                    csv_bytes = _build_csv_bytes(sorted_entries)

                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header(
                    "Content-Disposition",
                    f'attachment; filename="{filename}"',
                )
                self.send_header("Content-Length", str(len(csv_bytes)))
                self.end_headers()
                self.wfile.write(csv_bytes)
                return

            self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")

        except PermissionError as exc:
            self._send_error_json(HTTPStatus.FORBIDDEN, f"Permission denied: {exc}")
        except FileNotFoundError as exc:
            self._send_error_json(HTTPStatus.NOT_FOUND, str(exc))
        except NotADirectoryError as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
        except OSError as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()

            if path == "/api/open-explorer":
                target = body.get("path", "")
                if not target:
                    self._send_error_json(HTTPStatus.BAD_REQUEST, "Path is required.")
                    return
                open_in_file_explorer(target)
                self._send_json(HTTPStatus.OK, {"status": "opened", "path": target})
                return

            if path == "/api/jobs/cancel":
                job_id = str(body.get("job_id", "")).strip()
                if not job_id:
                    self._send_error_json(HTTPStatus.BAD_REQUEST, "job_id is required.")
                    return
                ok = JOB_MANAGER.cancel_job(job_id)
                if not ok:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "Scan job not found.")
                    return
                self._send_json(HTTPStatus.OK, {"job_id": job_id, "cancelling": True})
                return

            if path == "/api/jobs/start":
                job_type = str(body.get("type", "dashboard")).strip()
                target = str(body.get("path", "")).strip()
                top_n = min(max(1, int(body.get("top_n", 20))), 200)
                recursive = _parse_bool(body.get("recursive", True), True)
                exclude_empty = _parse_bool(body.get("exclude_empty", True), True)

                if job_type != "largest_pc":
                    if not target or not is_valid_directory(target):
                        self._send_error_json(
                            HTTPStatus.BAD_REQUEST,
                            f"Invalid or inaccessible directory: {target}",
                        )
                        return

                if job_type == "dashboard":
                    def _run(cancel_event, update_progress):
                        return run_full_storage_analysis(
                            target,
                            top_n=top_n,
                            include_duplicates=True,
                            exclude_empty_duplicates=exclude_empty,
                            cancel_event=cancel_event,
                            progress_callback=update_progress,
                        )
                elif job_type == "largest_pc":
                    drives = get_available_drives()
                    if not drives:
                        self._send_error_json(
                            HTTPStatus.BAD_REQUEST, "No accessible local drives found."
                        )
                        return

                    def _run(cancel_event, update_progress):
                        def _cb(files_s, dirs_s, bytes_s, curr):
                            update_progress(
                                {
                                    "phase": "Scanning local drives for largest files...",
                                    "files_scanned": files_s,
                                    "dirs_scanned": dirs_s,
                                    "bytes_scanned": bytes_s,
                                    "bytes_scanned_display": format_size(bytes_s),
                                    "current_item": curr,
                                }
                            )

                        entries, stats = find_largest_files_detailed(
                            drives,
                            top_n=top_n,
                            cancel_event=cancel_event,
                            progress_callback=_cb,
                        )
                        return {
                            "entries": [_entry_to_dict(e) for e in entries],
                            "stats": stats,
                            "warnings": stats["warnings"],
                        }
                elif job_type == "largest_folder":
                    def _run(cancel_event, update_progress):
                        def _cb(files_s, dirs_s, bytes_s, curr):
                            update_progress(
                                {
                                    "phase": "Scanning folder for largest files...",
                                    "files_scanned": files_s,
                                    "dirs_scanned": dirs_s,
                                    "bytes_scanned": bytes_s,
                                    "bytes_scanned_display": format_size(bytes_s),
                                    "current_item": curr,
                                }
                            )

                        entries, stats = find_largest_files_detailed(
                            target,
                            top_n=top_n,
                            cancel_event=cancel_event,
                            progress_callback=_cb,
                        )
                        return {
                            "entries": [_entry_to_dict(e) for e in entries],
                            "stats": stats,
                            "warnings": stats["warnings"],
                        }
                elif job_type == "duplicates":
                    def _run(cancel_event, update_progress):
                        def _cb(hashed, total_cands):
                            update_progress(
                                {
                                    "phase": "Hashing candidate duplicates (SHA-256)...",
                                    "hashed_files": hashed,
                                    "total_candidates": total_cands,
                                }
                            )

                        rows, summary, warnings = find_duplicates(
                            target,
                            cancel_event=cancel_event,
                            progress_callback=_cb,
                            exclude_empty=exclude_empty,
                        )
                        return {"rows": rows, "summary": summary, "warnings": warnings}
                elif job_type == "folder_storage":
                    def _run(cancel_event, update_progress):
                        def _cb(files_s, bytes_s, curr):
                            update_progress(
                                {
                                    "phase": "Calculating folder-wise storage...",
                                    "files_scanned": files_s,
                                    "bytes_scanned": bytes_s,
                                    "bytes_scanned_display": format_size(bytes_s),
                                    "current_item": curr,
                                }
                            )

                        return analyze_folder_storage(
                            target, cancel_event=cancel_event, progress_callback=_cb
                        )
                elif job_type == "storage_categories":
                    def _run(cancel_event, update_progress):
                        def _cb(files_s, bytes_s, curr):
                            update_progress(
                                {
                                    "phase": "Analyzing file type storage...",
                                    "files_scanned": files_s,
                                    "bytes_scanned": bytes_s,
                                    "bytes_scanned_display": format_size(bytes_s),
                                    "current_item": curr,
                                }
                            )

                        return analyze_storage_categories(
                            target,
                            recursive=recursive,
                            cancel_event=cancel_event,
                            progress_callback=_cb,
                        )
                else:
                    self._send_error_json(
                        HTTPStatus.BAD_REQUEST, f"Unsupported scan type: {job_type}"
                    )
                    return

                job_id = JOB_MANAGER.start_job(job_type, _run)
                self._send_json(HTTPStatus.OK, {"job_id": job_id, "status": "running"})
                return

            self._send_error_json(
                HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}"
            )
        except FileNotFoundError as exc:
            self._send_error_json(HTTPStatus.NOT_FOUND, str(exc))
        except ValueError as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
        except OSError as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))


def create_server(host=DEFAULT_HOST, port=DEFAULT_PORT):
    """Create and return a ThreadingHTTPServer instance."""
    return ThreadingHTTPServer((host, port), FileSystemAnalyzerRequestHandler)


def main():
    parser = argparse.ArgumentParser(
        description="Launch the File System Analyzer local web UI server."
    )
    parser.add_argument(
        "--host", default=DEFAULT_HOST, help=f"Bind host (default: {DEFAULT_HOST})"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"Bind port (default: {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Automatically open the web UI in the default browser.",
    )
    args = parser.parse_args()

    server = create_server(host=args.host, port=args.port)
    actual_port = server.server_address[1]
    url = f"http://{args.host}:{actual_port}/"
    print(f"File System Analyzer Web UI running at {url}", flush=True)

    if args.open:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
