"""
search.py
Implements recursive and non-recursive file/directory searching
using os.walk() and os.scandir(), supporting partial name matching,
case-insensitive search, and extension filtering.
"""

import os
from pathlib import Path

from file_operations import get_file_metadata


def _normalize_extension(ext_text):
    """Normalize an extension filter string like 'pdf', '.pdf', or '*.pdf' to '.pdf'."""
    cleaned = (ext_text or "").strip().lower()
    if not cleaned:
        return ""
    if cleaned.startswith("*"):
        cleaned = cleaned[1:]
    if cleaned and not cleaned.startswith("."):
        cleaned = "." + cleaned
    return cleaned


def _matches_criteria(name, is_dir, query_lower, ext_filter):
    """Check whether a file or directory name matches search query and extension filter."""
    name_lower = name.lower()

    # If an explicit extension filter is given, folders generally do not match file extensions
    if ext_filter:
        if is_dir:
            return False
        if Path(name_lower).suffix != ext_filter:
            return False

    if not query_lower:
        return True

    # Allow users to type wildcard patterns like '*.pdf' in the main search box
    if query_lower.startswith("*.") and len(query_lower) > 2:
        target_ext = query_lower[1:]
        return (not is_dir) and (Path(name_lower).suffix == target_ext)

    return query_lower in name_lower


def search_files(
    root_dir,
    query="",
    extension="",
    recursive=True,
    include_folders=True,
    cancel_event=None,
    progress_callback=None,
):
    """
    Search for files and folders inside root_dir.

    Parameters:
        root_dir (str): Directory to search in.
        query (str): Keyword or partial filename (case-insensitive).
        extension (str): Optional extension filter (e.g. '.pdf' or 'txt').
        recursive (bool): If True, traverses subdirectories via os.walk().
        include_folders (bool): Whether to include matching directory names.
        cancel_event (threading.Event | None): Optional event to stop long scans.
        progress_callback (callable | None): Optional callback receiving scanned count.

    Returns:
        tuple[list[FileEntry], list[str]]: (matching_entries, warnings)
    """
    if not os.path.isdir(root_dir):
        raise NotADirectoryError(f"Invalid search directory: {root_dir}")

    query_lower = (query or "").strip().lower()
    ext_filter = _normalize_extension(extension)

    results = []
    warnings = []
    scanned_count = 0

    if not recursive:
        try:
            with os.scandir(root_dir) as it:
                for entry in it:
                    if cancel_event and cancel_event.is_set():
                        break
                    scanned_count += 1
                    try:
                        is_dir = entry.is_dir(follow_symlinks=False)
                        if is_dir and not include_folders:
                            continue
                        if _matches_criteria(entry.name, is_dir, query_lower, ext_filter):
                            results.append(
                                get_file_metadata(entry.path, is_dir_hint=is_dir)
                            )
                    except OSError as exc:
                        warnings.append(f"Skipped '{entry.name}': {exc}")
        except OSError as exc:
            warnings.append(f"Cannot scan '{root_dir}': {exc}")
    else:
        def _on_walk_error(err):
            warnings.append(f"Access denied or error in '{err.filename}': {err}")

        for current_root, dirs, files in os.walk(
            root_dir, followlinks=False, onerror=_on_walk_error
        ):
            if cancel_event and cancel_event.is_set():
                break

            # Avoid descending into symlinked folders to prevent infinite loops
            safe_dirs = []
            for dname in dirs:
                dpath = os.path.join(current_root, dname)
                if os.path.islink(dpath):
                    continue
                safe_dirs.append(dname)
                scanned_count += 1
                if include_folders and _matches_criteria(
                    dname, True, query_lower, ext_filter
                ):
                    try:
                        results.append(get_file_metadata(dpath, is_dir_hint=True))
                    except OSError as exc:
                        warnings.append(f"Skipped folder '{dpath}': {exc}")

            dirs[:] = safe_dirs

            for fname in files:
                if cancel_event and cancel_event.is_set():
                    break
                scanned_count += 1
                if _matches_criteria(fname, False, query_lower, ext_filter):
                    fpath = os.path.join(current_root, fname)
                    try:
                        results.append(get_file_metadata(fpath, is_dir_hint=False))
                    except OSError as exc:
                        warnings.append(f"Skipped file '{fpath}': {exc}")

            if progress_callback and scanned_count % 250 == 0:
                progress_callback(scanned_count)

    return results, warnings
