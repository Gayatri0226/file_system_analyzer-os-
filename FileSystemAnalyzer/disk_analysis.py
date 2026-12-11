"""
disk_analysis.py
Implements OS disk space statistics (shutil.disk_usage),
recursive directory size calculation, and largest files discovery.
"""

from dataclasses import asdict
import heapq
import os
from pathlib import Path
import shutil
import string

from duplicate_detection import detect_duplicates_from_size_groups
from file_operations import get_file_metadata
from utils import STORAGE_CATEGORY_ORDER, categorize_storage_type, format_size


BYTES_PER_GB = 1024 ** 3


def get_drive_root(path):
    """
    Automatically detect the drive or mount root containing the given path.
    Examples:
        'C:/Users/Alice' -> 'C:\\' on Windows
        '/home/alice'    -> '/' on Linux
    """
    if not path:
        path = os.getcwd()
    try:
        resolved = Path(path).resolve()
        anchor = resolved.anchor
        if anchor:
            return anchor
    except OSError:
        pass

    drive, _ = os.path.splitdrive(os.path.abspath(path))
    if drive:
        return drive + os.sep
    return os.path.abspath(os.sep)


def get_disk_usage(path):
    """
    Retrieve disk usage statistics for the drive containing `path`
    using shutil.disk_usage().

    Returns a dictionary with GB values and percentages.
    """
    drive_root = get_drive_root(path)
    target = path if os.path.exists(path) else drive_root
    usage = shutil.disk_usage(target)

    total_bytes = usage.total
    used_bytes = usage.used
    free_bytes = usage.free

    used_percent = (used_bytes / total_bytes * 100.0) if total_bytes > 0 else 0.0
    free_percent = (free_bytes / total_bytes * 100.0) if total_bytes > 0 else 0.0

    return {
        "drive": drive_root,
        "total_bytes": total_bytes,
        "used_bytes": used_bytes,
        "free_bytes": free_bytes,
        "total_gb": total_bytes / BYTES_PER_GB,
        "used_gb": used_bytes / BYTES_PER_GB,
        "free_gb": free_bytes / BYTES_PER_GB,
        "used_percent": used_percent,
        "free_percent": free_percent,
    }


def calculate_directory_size(directory_path, cancel_event=None, progress_callback=None):
    """
    Recursively calculate the total size, file count, and subdirectory count
    of directory_path using os.walk() without following symbolic links.

    Handles inaccessible files and directories gracefully.
    """
    if not os.path.isdir(directory_path):
        raise NotADirectoryError(f"Invalid directory: {directory_path}")

    total_bytes = 0
    file_count = 0
    subdir_count = 0
    warnings = []
    cancelled = False

    def _on_walk_error(err):
        warnings.append(f"Inaccessible folder '{err.filename}': {err}")

    for root, dirs, files in os.walk(
        directory_path, followlinks=False, onerror=_on_walk_error
    ):
        if cancel_event and cancel_event.is_set():
            cancelled = True
            break

        # Filter out symlinked directories to prevent infinite recursion
        real_dirs = []
        for dname in dirs:
            dpath = os.path.join(root, dname)
            if not os.path.islink(dpath):
                real_dirs.append(dname)
        dirs[:] = real_dirs
        subdir_count += len(real_dirs)

        for fname in files:
            if cancel_event and cancel_event.is_set():
                cancelled = True
                break
            fpath = os.path.join(root, fname)
            try:
                if os.path.islink(fpath):
                    continue
                stat_res = os.lstat(fpath)
                total_bytes += stat_res.st_size
                file_count += 1
            except (PermissionError, FileNotFoundError, OSError) as exc:
                warnings.append(f"Skipped '{fpath}': {exc}")

        if progress_callback and file_count > 0 and file_count % 300 == 0:
            progress_callback(file_count, total_bytes)

    dir_name = os.path.basename(os.path.normpath(directory_path)) or directory_path
    return {
        "directory_name": dir_name,
        "directory_path": directory_path,
        "total_bytes": total_bytes,
        "total_size_display": format_size(total_bytes),
        "file_count": file_count,
        "subdir_count": subdir_count,
        "warnings": warnings,
        "cancelled": cancelled,
    }


def get_available_drives():
    """
    Detect accessible local drives on Windows (preferring fixed drives)
    or ['/'] on POSIX systems for system-wide storage scans.
    """
    if os.name != "nt":
        return ["/"] if os.path.isdir("/") else []

    drives = []
    get_drive_type = None
    try:
        import ctypes
        get_drive_type = ctypes.windll.kernel32.GetDriveTypeW
    except Exception:
        get_drive_type = None

    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if not os.path.exists(root):
            continue
        if get_drive_type is not None:
            # 2 = DRIVE_REMOVABLE, 3 = DRIVE_FIXED (skip CD-ROM=5, Network=4, Unknown=0/1)
            dtype = get_drive_type(root)
            if dtype not in (2, 3):
                continue
        drives.append(root)
    return drives


def find_largest_files_detailed(
    root_paths, top_n=20, cancel_event=None, progress_callback=None
):
    """
    Identify the top N largest files across one or more root directories.
    Uses a bounded min-heap of size `top_n` (O(top_n) memory) so scanning entire
    drives stays memory-safe and handles permission errors gracefully.

    Returns:
        tuple[list[FileEntry], dict]: (entries, stats)
    """
    if isinstance(root_paths, (str, os.PathLike)):
        roots = [str(root_paths)]
    else:
        roots = [str(p) for p in root_paths if p]

    if not roots:
        raise ValueError("At least one valid directory or drive path is required.")

    valid_roots = []
    warnings = []
    for root_dir in roots:
        if os.path.isdir(root_dir):
            valid_roots.append(root_dir)
        else:
            warnings.append(f"Inaccessible or invalid root '{root_dir}'")

    if not valid_roots and len(roots) == 1:
        raise NotADirectoryError(f"Invalid directory: {roots[0]}")

    top_n = max(1, int(top_n))
    heap = []  # min-heap of (size_bytes, seq_id, full_path)
    seq = 0
    files_scanned = 0
    dirs_scanned = 0
    bytes_scanned = 0
    cancelled = False

    def _on_walk_error(err):
        warnings.append(f"Inaccessible folder '{err.filename}': {err}")

    for root_dir in valid_roots:
        if cancel_event and cancel_event.is_set():
            cancelled = True
            break

        for current_root, dirs, files in os.walk(
            root_dir, followlinks=False, onerror=_on_walk_error
        ):
            if cancel_event and cancel_event.is_set():
                cancelled = True
                break

            dirs[:] = [
                d for d in dirs if not os.path.islink(os.path.join(current_root, d))
            ]
            dirs_scanned += len(dirs)

            for fname in files:
                if cancel_event and cancel_event.is_set():
                    cancelled = True
                    break
                fpath = os.path.join(current_root, fname)
                try:
                    if os.path.islink(fpath):
                        continue
                    size_bytes = os.lstat(fpath).st_size
                except (PermissionError, FileNotFoundError, OSError) as exc:
                    warnings.append(f"Skipped '{fpath}': {exc}")
                    continue

                files_scanned += 1
                bytes_scanned += size_bytes
                seq += 1
                item = (size_bytes, seq, fpath)
                if len(heap) < top_n:
                    heapq.heappush(heap, item)
                elif size_bytes > heap[0][0]:
                    heapq.heappushpop(heap, item)

                if progress_callback and files_scanned % 400 == 0:
                    progress_callback(files_scanned, dirs_scanned, bytes_scanned, current_root)

    top_items = sorted(heap, key=lambda item: (-item[0], item[2].lower()))
    entries = [get_file_metadata(fpath, is_dir_hint=False) for _, _, fpath in top_items]

    stats = {
        "roots_scanned": valid_roots,
        "files_scanned": files_scanned,
        "dirs_scanned": dirs_scanned,
        "bytes_scanned": bytes_scanned,
        "bytes_scanned_display": format_size(bytes_scanned),
        "warnings": warnings,
        "cancelled": cancelled,
    }
    return entries, stats


def find_largest_files(
    directory_path, top_n=20, cancel_event=None, progress_callback=None
):
    """
    Backward-compatible wrapper returning (largest_file_entries, warnings).
    """
    entries, stats = find_largest_files_detailed(
        directory_path,
        top_n=top_n,
        cancel_event=cancel_event,
        progress_callback=progress_callback,
    )
    return entries, stats["warnings"]


def analyze_folder_storage(
    directory_path, cancel_event=None, progress_callback=None
):
    """
    Calculate immediate subfolder sizes recursively and rank folders by storage
    consumption. Root-level files directly inside `directory_path` are tracked
    separately so percentages sum accurately against total directory usage.
    """
    if not os.path.isdir(directory_path):
        raise NotADirectoryError(f"Invalid directory: {directory_path}")

    norm_root = os.path.normpath(directory_path)
    folder_map = {}
    root_files_bytes = 0
    root_files_count = 0
    total_bytes = 0
    total_files = 0
    total_subdirs = 0
    warnings = []
    cancelled = False

    def _on_walk_error(err):
        warnings.append(f"Inaccessible folder '{err.filename}': {err}")

    for current_root, dirs, files in os.walk(
        norm_root, followlinks=False, onerror=_on_walk_error
    ):
        if cancel_event and cancel_event.is_set():
            cancelled = True
            break

        dirs[:] = [
            d for d in dirs if not os.path.islink(os.path.join(current_root, d))
        ]
        rel = os.path.relpath(current_root, norm_root)

        if rel == ".":
            for dname in dirs:
                folder_map.setdefault(
                    dname,
                    {
                        "name": dname,
                        "path": os.path.join(norm_root, dname),
                        "total_bytes": 0,
                        "file_count": 0,
                        "subdir_count": 0,
                        "is_root_files": False,
                    },
                )
            total_subdirs += len(dirs)
            top_folder = None
        else:
            top_folder = rel.split(os.sep)[0]
            bucket = folder_map.setdefault(
                top_folder,
                {
                    "name": top_folder,
                    "path": os.path.join(norm_root, top_folder),
                    "total_bytes": 0,
                    "file_count": 0,
                    "subdir_count": 0,
                    "is_root_files": False,
                },
            )
            bucket["subdir_count"] += len(dirs)
            total_subdirs += len(dirs)

        for fname in files:
            if cancel_event and cancel_event.is_set():
                cancelled = True
                break
            fpath = os.path.join(current_root, fname)
            try:
                if os.path.islink(fpath):
                    continue
                size_bytes = os.lstat(fpath).st_size
            except (PermissionError, FileNotFoundError, OSError) as exc:
                warnings.append(f"Skipped '{fpath}': {exc}")
                continue

            total_bytes += size_bytes
            total_files += 1
            if top_folder is None:
                root_files_bytes += size_bytes
                root_files_count += 1
            else:
                folder_map[top_folder]["total_bytes"] += size_bytes
                folder_map[top_folder]["file_count"] += 1

            if progress_callback and total_files % 400 == 0:
                progress_callback(total_files, total_bytes, current_root)

    ranked = list(folder_map.values())
    if root_files_count > 0:
        ranked.append(
            {
                "name": "(Root Files)",
                "path": norm_root,
                "total_bytes": root_files_bytes,
                "file_count": root_files_count,
                "subdir_count": 0,
                "is_root_files": True,
            }
        )

    ranked.sort(key=lambda item: (-item["total_bytes"], -item["file_count"], item["name"].lower()))
    for item in ranked:
        item["size_display"] = format_size(item["total_bytes"])
        item["percent"] = (
            (item["total_bytes"] / total_bytes * 100.0) if total_bytes > 0 else 0.0
        )

    return {
        "directory": norm_root,
        "folders": ranked,
        "total_bytes": total_bytes,
        "total_size_display": format_size(total_bytes),
        "total_files": total_files,
        "total_subdirs": total_subdirs,
        "warnings": warnings,
        "cancelled": cancelled,
    }


def run_full_storage_analysis(
    directory_path,
    top_n=20,
    include_duplicates=True,
    exclude_empty_duplicates=True,
    cancel_event=None,
    progress_callback=None,
):
    """
    Execute a unified, read-only OS storage analysis in a single directory walk
    followed by selective SHA-256 duplicate hashing:
    - Total files scanned, folders scanned, and total storage analyzed
    - Folder-wise storage ranking
    - File type statistics (Images, Videos, Documents, Audio, Archives, Others)
    - Top N largest files (bounded min-heap)
    - Duplicate file groups & potential storage savings
    - Drive disk usage statistics
    """
    if not os.path.isdir(directory_path):
        raise NotADirectoryError(f"Invalid directory: {directory_path}")

    norm_root = os.path.normpath(directory_path)
    top_n = max(1, int(top_n))

    folder_map = {}
    root_files_bytes = 0
    root_files_count = 0
    cat_stats = {
        cat: {"count": 0, "total_bytes": 0} for cat in STORAGE_CATEGORY_ORDER
    }
    largest_heap = []
    size_groups = {}
    seq = 0
    total_bytes = 0
    total_files = 0
    total_subdirs = 0
    warnings = []
    cancelled = False

    def _emit_progress(phase, **extra):
        if progress_callback:
            progress_callback(
                {
                    "phase": phase,
                    "files_scanned": total_files,
                    "dirs_scanned": total_subdirs,
                    "bytes_scanned": total_bytes,
                    "bytes_scanned_display": format_size(total_bytes),
                    **extra,
                }
            )

    def _on_walk_error(err):
        warnings.append(f"Inaccessible folder '{err.filename}': {err}")

    for current_root, dirs, files in os.walk(
        norm_root, followlinks=False, onerror=_on_walk_error
    ):
        if cancel_event and cancel_event.is_set():
            cancelled = True
            break

        dirs[:] = [
            d for d in dirs if not os.path.islink(os.path.join(current_root, d))
        ]
        rel = os.path.relpath(current_root, norm_root)

        if rel == ".":
            for dname in dirs:
                folder_map.setdefault(
                    dname,
                    {
                        "name": dname,
                        "path": os.path.join(norm_root, dname),
                        "total_bytes": 0,
                        "file_count": 0,
                        "subdir_count": 0,
                        "is_root_files": False,
                    },
                )
            total_subdirs += len(dirs)
            top_folder = None
        else:
            top_folder = rel.split(os.sep)[0]
            bucket = folder_map.setdefault(
                top_folder,
                {
                    "name": top_folder,
                    "path": os.path.join(norm_root, top_folder),
                    "total_bytes": 0,
                    "file_count": 0,
                    "subdir_count": 0,
                    "is_root_files": False,
                },
            )
            bucket["subdir_count"] += len(dirs)
            total_subdirs += len(dirs)

        for fname in files:
            if cancel_event and cancel_event.is_set():
                cancelled = True
                break
            fpath = os.path.join(current_root, fname)
            try:
                if os.path.islink(fpath):
                    continue
                size_bytes = os.lstat(fpath).st_size
            except (PermissionError, FileNotFoundError, OSError) as exc:
                warnings.append(f"Skipped '{fpath}': {exc}")
                continue

            total_bytes += size_bytes
            total_files += 1

            # Folder attribution
            if top_folder is None:
                root_files_bytes += size_bytes
                root_files_count += 1
            else:
                folder_map[top_folder]["total_bytes"] += size_bytes
                folder_map[top_folder]["file_count"] += 1

            # File type category attribution
            ext = Path(fname).suffix.lower()
            cat = categorize_storage_type(ext)
            cat_stats[cat]["count"] += 1
            cat_stats[cat]["total_bytes"] += size_bytes

            # Top N largest bounded min-heap
            seq += 1
            item = (size_bytes, seq, fpath)
            if len(largest_heap) < top_n:
                heapq.heappush(largest_heap, item)
            elif size_bytes > largest_heap[0][0]:
                heapq.heappushpop(largest_heap, item)

            # Size grouping for duplicate detection
            if include_duplicates:
                size_groups.setdefault(size_bytes, []).append(fpath)

            if total_files % 350 == 0:
                _emit_progress("Scanning files & folders", current_item=current_root)

    # Finalize folder ranking
    ranked_folders = list(folder_map.values())
    if root_files_count > 0:
        ranked_folders.append(
            {
                "name": "(Root Files)",
                "path": norm_root,
                "total_bytes": root_files_bytes,
                "file_count": root_files_count,
                "subdir_count": 0,
                "is_root_files": True,
            }
        )
    ranked_folders.sort(
        key=lambda item: (-item["total_bytes"], -item["file_count"], item["name"].lower())
    )
    for item in ranked_folders:
        item["size_display"] = format_size(item["total_bytes"])
        item["percent"] = (
            (item["total_bytes"] / total_bytes * 100.0) if total_bytes > 0 else 0.0
        )

    # Finalize category stats
    category_rows = []
    for cat in STORAGE_CATEGORY_ORDER:
        c_bytes = cat_stats[cat]["total_bytes"]
        c_count = cat_stats[cat]["count"]
        category_rows.append(
            {
                "category": cat,
                "count": c_count,
                "total_bytes": c_bytes,
                "size_display": format_size(c_bytes),
                "size_percent": (c_bytes / total_bytes * 100.0) if total_bytes > 0 else 0.0,
                "count_percent": (c_count / total_files * 100.0) if total_files > 0 else 0.0,
            }
        )
    category_rows.sort(
        key=lambda item: (-item["total_bytes"], -item["count"], item["category"])
    )

    # Finalize top N largest files
    top_items = sorted(largest_heap, key=lambda item: (-item[0], item[2].lower()))
    largest_entries = [
        asdict(get_file_metadata(fpath, is_dir_hint=False))
        for _, _, fpath in top_items
    ]

    # Finalize duplicates via SHA-256 hashing on size collisions
    dup_rows = []
    dup_summary = {
        "total_files_scanned": total_files,
        "total_candidates_hashed": 0,
        "total_groups": 0,
        "total_duplicate_files": 0,
        "wasted_bytes": 0,
        "wasted_display": format_size(0),
        "cancelled": cancelled,
    }
    if include_duplicates and not cancelled:
        def _hash_progress(hashed, total_cands):
            _emit_progress(
                "Hashing duplicate candidates (SHA-256)",
                hashed_files=hashed,
                total_candidates=total_cands,
            )

        dup_rows, dup_summary, dup_warnings = detect_duplicates_from_size_groups(
            size_groups,
            total_scanned=total_files,
            exclude_empty=exclude_empty_duplicates,
            cancel_event=cancel_event,
            progress_callback=_hash_progress,
        )
        warnings.extend(dup_warnings)

    disk_stats = get_disk_usage(norm_root)
    return {
        "directory": norm_root,
        "directory_name": os.path.basename(norm_root) or norm_root,
        "summary": {
            "total_files_scanned": total_files,
            "total_folders_scanned": total_subdirs,
            "total_storage_bytes": total_bytes,
            "total_storage_display": format_size(total_bytes),
            "duplicate_groups": dup_summary["total_groups"],
            "duplicate_files": dup_summary["total_duplicate_files"],
            "potential_savings_bytes": dup_summary["wasted_bytes"],
            "potential_savings_display": dup_summary["wasted_display"],
            "largest_file": largest_entries[0] if largest_entries else None,
            "warnings_count": len(warnings),
            "cancelled": bool(cancelled or (cancel_event and cancel_event.is_set())),
        },
        "disk": disk_stats,
        "folders": ranked_folders,
        "categories": category_rows,
        "largest_files": largest_entries,
        "duplicates": {
            "rows": dup_rows,
            "summary": dup_summary,
        },
        "warnings": warnings,
    }
