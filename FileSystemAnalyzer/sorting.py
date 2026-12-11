"""
sorting.py
Implements sorting logic for FileEntry objects by Name, File Size,
Modification Date, and File Type while keeping folders consistently separated.
"""

SORT_OPTIONS = ("Name", "File Size", "Modification Date", "File Type")


def _sort_key(entry, sort_by):
    """Return a consistent, type-safe sort key for a FileEntry."""
    if sort_by == "File Size":
        # Always sort using raw numeric byte count, never formatted text
        return (entry.size_bytes, entry.name.lower())
    if sort_by == "Modification Date":
        ts = entry.modified_ts if entry.modified_ts is not None else -1.0
        return (ts, entry.name.lower())
    if sort_by == "File Type":
        return (entry.file_type.lower(), entry.name.lower())
    # Default: Name
    return (entry.name.lower(), entry.path.lower())


def sort_entries(entries, sort_by="Name", ascending=True, folders_first=True):
    """
    Sort a list of FileEntry objects.

    When folders_first is True (default), directories are sorted separately
    from files and placed at the top so folders and files remain clearly separated
    in both ascending and descending order.
    """
    if not entries:
        return []

    reverse = not ascending

    if not folders_first:
        return sorted(entries, key=lambda e: _sort_key(e, sort_by), reverse=reverse)

    folders = [entry for entry in entries if entry.is_dir]
    files = [entry for entry in entries if not entry.is_dir]

    folders.sort(key=lambda e: _sort_key(e, sort_by), reverse=reverse)
    files.sort(key=lambda e: _sort_key(e, sort_by), reverse=reverse)

    return folders + files
