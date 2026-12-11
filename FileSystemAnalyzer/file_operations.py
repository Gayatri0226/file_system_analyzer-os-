"""
file_operations.py
Handles directory reading, file metadata retrieval via os.stat() and pathlib,
and file type breakdown analysis.
All operations are strictly read-only.
"""

from dataclasses import dataclass
import os
from pathlib import Path

from permissions import analyze_permissions
from utils import (
    STORAGE_CATEGORY_ORDER,
    categorize_extension,
    categorize_storage_type,
    format_size,
    format_timestamp,
    get_creation_timestamp,
    get_file_type_label,
)


@dataclass
class FileEntry:
    """Represents metadata for a single file or directory."""

    name: str
    extension: str
    file_type: str
    is_dir: bool
    size_bytes: int
    size_display: str
    modified_ts: float | None
    created_ts: float | None
    accessed_ts: float | None
    modified_display: str
    created_display: str
    accessed_display: str
    permissions_info: dict
    permissions_display: str
    path: str
    error: str | None = None


def get_file_metadata(path, is_dir_hint=None):
    """
    Retrieve comprehensive metadata for a single file or folder.
    Uses os.stat() (with os.lstat() fallback for broken symlinks) and handles
    permission/access errors gracefully without crashing.
    """
    path_obj = Path(path)
    full_path = str(path_obj)
    name = path_obj.name or full_path

    stat_result = None
    error_msg = None
    is_dir = bool(is_dir_hint) if is_dir_hint is not None else False

    try:
        stat_result = os.stat(full_path)
        is_dir = os.path.isdir(full_path)
    except OSError as exc:
        # Fallback to lstat in case of a broken symbolic link
        try:
            stat_result = os.lstat(full_path)
            is_dir = os.path.isdir(full_path)
        except OSError as lstat_exc:
            error_msg = str(lstat_exc) or str(exc)
            if is_dir_hint is None:
                is_dir = False

    extension = "" if is_dir else path_obj.suffix.lower()
    file_type = get_file_type_label(name, is_dir=is_dir)

    if stat_result is not None:
        size_bytes = 0 if is_dir else stat_result.st_size
        size_display = "<DIR>" if is_dir else format_size(size_bytes)
        modified_ts = stat_result.st_mtime
        created_ts = get_creation_timestamp(stat_result)
        accessed_ts = stat_result.st_atime
    else:
        size_bytes = 0
        size_display = "<DIR>" if is_dir else "N/A"
        modified_ts = None
        created_ts = None
        accessed_ts = None

    perms_info = analyze_permissions(full_path, stat_result=stat_result)

    return FileEntry(
        name=name,
        extension=extension,
        file_type=file_type,
        is_dir=is_dir,
        size_bytes=size_bytes,
        size_display=size_display,
        modified_ts=modified_ts,
        created_ts=created_ts,
        accessed_ts=accessed_ts,
        modified_display=format_timestamp(modified_ts),
        created_display=format_timestamp(created_ts),
        accessed_display=format_timestamp(accessed_ts),
        permissions_info=perms_info,
        permissions_display=perms_info["compact"],
        path=full_path,
        error=error_msg,
    )


def list_directory(directory_path):
    """
    List all immediate files and subdirectories inside directory_path.
    Folders are placed before files so they appear separated.

    Returns:
        tuple[list[FileEntry], list[str]]: (entries, warning_messages)
    Raises:
        FileNotFoundError, NotADirectoryError, PermissionError, OSError
        if the target directory itself cannot be opened.
    """
    if not os.path.exists(directory_path):
        raise FileNotFoundError(f"Directory does not exist: {directory_path}")
    if not os.path.isdir(directory_path):
        raise NotADirectoryError(f"Selected path is not a directory: {directory_path}")

    folders = []
    files = []
    warnings = []

    with os.scandir(directory_path) as it:
        for dir_entry in it:
            try:
                is_dir = dir_entry.is_dir(follow_symlinks=False)
                entry_meta = get_file_metadata(dir_entry.path, is_dir_hint=is_dir)
                if entry_meta.error:
                    warnings.append(f"{dir_entry.name}: {entry_meta.error}")
                if entry_meta.is_dir:
                    folders.append(entry_meta)
                else:
                    files.append(entry_meta)
            except (PermissionError, FileNotFoundError, OSError) as exc:
                # Handle files deleted or locked while scanning
                warnings.append(f"Skipped '{dir_entry.name}': {exc}")

    # Default ordering: alphabetical within folders and files separately
    folders.sort(key=lambda e: e.name.lower())
    files.sort(key=lambda e: e.name.lower())

    return folders + files, warnings


def analyze_file_types(directory_path, recursive=False, cancel_event=None):
    """
    Count files grouped by readable file type categories and exact extensions.

    Returns:
        tuple[dict[str, int], dict[str, int], list[str]]:
            (category_counts, extension_counts, warnings)
    """
    if not os.path.isdir(directory_path):
        raise NotADirectoryError(f"Invalid directory: {directory_path}")

    category_counts = {}
    extension_counts = {}
    warnings = []

    def _record_file(filename):
        ext = Path(filename).suffix.lower() or "(No Extension)"
        category = categorize_extension("" if ext == "(No Extension)" else ext)
        category_counts[category] = category_counts.get(category, 0) + 1
        extension_counts[ext] = extension_counts.get(ext, 0) + 1

    if not recursive:
        try:
            with os.scandir(directory_path) as it:
                for entry in it:
                    if cancel_event and cancel_event.is_set():
                        break
                    try:
                        if entry.is_file(follow_symlinks=False):
                            _record_file(entry.name)
                    except OSError as exc:
                        warnings.append(f"Skipped '{entry.name}': {exc}")
        except OSError as exc:
            warnings.append(f"Cannot read '{directory_path}': {exc}")
    else:
        def _on_walk_error(err):
            warnings.append(f"Access error in '{err.filename}': {err}")

        for root, dirs, filenames in os.walk(
            directory_path, followlinks=False, onerror=_on_walk_error
        ):
            if cancel_event and cancel_event.is_set():
                break
            # Skip symlinked subdirectories to prevent loops
            dirs[:] = [
                d for d in dirs if not os.path.islink(os.path.join(root, d))
            ]
            for fname in filenames:
                if cancel_event and cancel_event.is_set():
                    break
                full = os.path.join(root, fname)
                if not os.path.islink(full):
                    _record_file(fname)

    # Sort categories by count descending
    sorted_categories = dict(
        sorted(category_counts.items(), key=lambda item: (-item[1], item[0]))
    )
    sorted_extensions = dict(
        sorted(extension_counts.items(), key=lambda item: (-item[1], item[0]))
    )
    return sorted_categories, sorted_extensions, warnings


def analyze_storage_categories(
    directory_path, recursive=True, cancel_event=None, progress_callback=None
):
    """
    Categorize files into Images, Videos, Documents, Audio, Archives, and Others,
    tracking both file count and total storage size (bytes) per category.
    """
    if not os.path.isdir(directory_path):
        raise NotADirectoryError(f"Invalid directory: {directory_path}")

    stats = {
        cat: {"count": 0, "total_bytes": 0} for cat in STORAGE_CATEGORY_ORDER
    }
    warnings = []
    total_files = 0
    total_bytes = 0
    cancelled = False

    def _record_file(fpath, fname):
        nonlocal total_files, total_bytes
        try:
            if os.path.islink(fpath):
                return
            size_bytes = os.lstat(fpath).st_size
        except (PermissionError, FileNotFoundError, OSError) as exc:
            warnings.append(f"Skipped '{fpath}': {exc}")
            return

        ext = Path(fname).suffix.lower()
        cat = categorize_storage_type(ext)
        stats[cat]["count"] += 1
        stats[cat]["total_bytes"] += size_bytes
        total_files += 1
        total_bytes += size_bytes

    if not recursive:
        try:
            with os.scandir(directory_path) as it:
                for entry in it:
                    if cancel_event and cancel_event.is_set():
                        cancelled = True
                        break
                    try:
                        if entry.is_file(follow_symlinks=False):
                            _record_file(entry.path, entry.name)
                    except OSError as exc:
                        warnings.append(f"Skipped '{entry.name}': {exc}")
        except OSError as exc:
            warnings.append(f"Cannot read '{directory_path}': {exc}")
    else:
        def _on_walk_error(err):
            warnings.append(f"Access error in '{err.filename}': {err}")

        for root, dirs, filenames in os.walk(
            directory_path, followlinks=False, onerror=_on_walk_error
        ):
            if cancel_event and cancel_event.is_set():
                cancelled = True
                break
            dirs[:] = [
                d for d in dirs if not os.path.islink(os.path.join(root, d))
            ]
            for fname in filenames:
                if cancel_event and cancel_event.is_set():
                    cancelled = True
                    break
                _record_file(os.path.join(root, fname), fname)
                if progress_callback and total_files % 400 == 0:
                    progress_callback(total_files, total_bytes, root)

    rows = []
    for cat in STORAGE_CATEGORY_ORDER:
        c_bytes = stats[cat]["total_bytes"]
        c_count = stats[cat]["count"]
        rows.append(
            {
                "category": cat,
                "count": c_count,
                "total_bytes": c_bytes,
                "size_display": format_size(c_bytes),
                "size_percent": (c_bytes / total_bytes * 100.0) if total_bytes > 0 else 0.0,
                "count_percent": (c_count / total_files * 100.0) if total_files > 0 else 0.0,
            }
        )

    rows.sort(key=lambda item: (-item["total_bytes"], -item["count"], item["category"]))
    return {
        "categories": rows,
        "total_files": total_files,
        "total_bytes": total_bytes,
        "total_size_display": format_size(total_bytes),
        "warnings": warnings,
        "cancelled": cancelled,
    }
