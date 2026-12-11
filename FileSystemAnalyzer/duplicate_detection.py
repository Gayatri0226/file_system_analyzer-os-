"""
duplicate_detection.py
Read-only duplicate file detector using size-grouping followed by
SHA-256 content hashing via hashlib.
Does not delete, move, or modify any files.
"""

import hashlib
import os

from utils import format_size


CHUNK_SIZE = 65536  # 64 KB chunks to handle large files safely in memory


def compute_file_hash(file_path, chunk_size=CHUNK_SIZE, cancel_event=None):
    """
    Compute the SHA-256 hexadecimal digest of a file by reading in chunks.
    Returns None if cancelled before completion.
    """
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        while True:
            if cancel_event and cancel_event.is_set():
                return None
            chunk = f.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def detect_duplicates_from_size_groups(
    size_groups,
    total_scanned=0,
    exclude_empty=False,
    cancel_event=None,
    progress_callback=None,
):
    """
    Given a mapping of {size_bytes: [file_paths]}, filter unique sizes,
    compute SHA-256 hashes for colliding sizes, and return duplicate rows,
    summary (including total potential storage savings), and warnings.
    """
    warnings = []
    candidate_groups = {
        size: paths
        for size, paths in size_groups.items()
        if len(paths) > 1 and (not exclude_empty or size > 0)
    }

    hash_groups = {}
    hashed_files = 0
    total_candidates = sum(len(paths) for paths in candidate_groups.values())

    for size_bytes, paths in candidate_groups.items():
        if cancel_event and cancel_event.is_set():
            break

        for fpath in paths:
            if cancel_event and cancel_event.is_set():
                break
            try:
                file_hash = compute_file_hash(fpath, cancel_event=cancel_event)
                if file_hash is None:
                    break
                hash_groups.setdefault((size_bytes, file_hash), []).append(fpath)
                hashed_files += 1
                if progress_callback and hashed_files % 25 == 0:
                    progress_callback(hashed_files, total_candidates)
            except (PermissionError, FileNotFoundError, OSError) as exc:
                warnings.append(f"Cannot hash '{fpath}': {exc}")

    if progress_callback and hashed_files > 0:
        progress_callback(hashed_files, total_candidates)

    duplicate_rows = []
    group_num = 0
    duplicate_file_count = 0
    wasted_bytes = 0

    sorted_groups = sorted(
        (
            (size_bytes, file_hash, paths)
            for (size_bytes, file_hash), paths in hash_groups.items()
            if len(paths) > 1
        ),
        key=lambda item: (-(item[0] * (len(item[2]) - 1)), -item[0], item[2][0].lower()),
    )

    for size_bytes, file_hash, paths in sorted_groups:
        group_num += 1
        group_label = f"Group {group_num}"
        duplicate_file_count += len(paths)
        group_savings = size_bytes * (len(paths) - 1)
        wasted_bytes += group_savings
        size_display = format_size(size_bytes)
        savings_display = format_size(group_savings)

        for fpath in sorted(paths, key=str.lower):
            duplicate_rows.append(
                {
                    "group": group_label,
                    "hash": file_hash,
                    "short_hash": file_hash[:12],
                    "name": os.path.basename(fpath),
                    "size_bytes": size_bytes,
                    "size_display": size_display,
                    "group_savings_bytes": group_savings,
                    "group_savings_display": savings_display,
                    "path": fpath,
                }
            )

    summary = {
        "total_files_scanned": total_scanned,
        "total_candidates_hashed": hashed_files,
        "total_groups": group_num,
        "total_duplicate_files": duplicate_file_count,
        "wasted_bytes": wasted_bytes,
        "wasted_display": format_size(wasted_bytes),
        "cancelled": bool(cancel_event and cancel_event.is_set()),
    }

    return duplicate_rows, summary, warnings


def find_duplicates(
    directory_path,
    cancel_event=None,
    progress_callback=None,
    exclude_empty=False,
):
    """
    Detect duplicate files (identical content) under directory_path.

    Process:
    1. Walk the directory recursively and group regular files by size.
    2. Ignore files that have a unique size (optimization).
    3. Compute SHA-256 hashes only for files sharing the same size.
    4. Group files with identical (size, hash) and return duplicate groups.

    Returns:
        tuple[list[dict], dict, list[str]]:
            (duplicate_rows, summary, warnings)
    """
    if not os.path.isdir(directory_path):
        raise NotADirectoryError(f"Invalid directory: {directory_path}")

    size_groups = {}
    warnings = []
    total_scanned = 0

    def _on_walk_error(err):
        warnings.append(f"Inaccessible folder '{err.filename}': {err}")

    # Step 1: Group files by byte size
    for root, dirs, files in os.walk(
        directory_path, followlinks=False, onerror=_on_walk_error
    ):
        if cancel_event and cancel_event.is_set():
            break

        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]

        for fname in files:
            if cancel_event and cancel_event.is_set():
                break
            fpath = os.path.join(root, fname)
            try:
                if os.path.islink(fpath):
                    continue
                size_bytes = os.lstat(fpath).st_size
                size_groups.setdefault(size_bytes, []).append(fpath)
                total_scanned += 1
            except (PermissionError, FileNotFoundError, OSError) as exc:
                warnings.append(f"Skipped '{fpath}': {exc}")

    duplicate_rows, summary, hash_warnings = detect_duplicates_from_size_groups(
        size_groups,
        total_scanned=total_scanned,
        exclude_empty=exclude_empty,
        cancel_event=cancel_event,
        progress_callback=progress_callback,
    )
    warnings.extend(hash_warnings)
    return duplicate_rows, summary, warnings
