"""
utils.py
Helper utilities for formatting sizes, timestamps, file types,
and safely interacting with the host operating system's file explorer.
"""

import os
import platform
import subprocess
from pathlib import Path
from datetime import datetime


# Mapping of common file extensions to user-friendly categories
EXTENSION_CATEGORIES = {
    # Documents & Text
    ".pdf": "PDF Files",
    ".txt": "Text Files",
    ".md": "Text Files",
    ".log": "Text Files",
    ".rtf": "Text Files",
    ".doc": "Document Files",
    ".docx": "Document Files",
    ".odt": "Document Files",
    ".xls": "Spreadsheet Files",
    ".xlsx": "Spreadsheet Files",
    ".csv": "Spreadsheet Files",
    ".ppt": "Presentation Files",
    ".pptx": "Presentation Files",
    # Images
    ".png": "Image Files",
    ".jpg": "Image Files",
    ".jpeg": "Image Files",
    ".gif": "Image Files",
    ".bmp": "Image Files",
    ".svg": "Image Files",
    ".webp": "Image Files",
    ".ico": "Image Files",
    # Python & Source Code
    ".py": "Python Files",
    ".pyw": "Python Files",
    ".c": "Code Files",
    ".cpp": "Code Files",
    ".h": "Code Files",
    ".java": "Code Files",
    ".js": "Code Files",
    ".ts": "Code Files",
    ".html": "Code Files",
    ".css": "Code Files",
    ".json": "Code Files",
    ".xml": "Code Files",
    ".sql": "Code Files",
    ".sh": "Code Files",
    ".bat": "Code Files",
    ".ps1": "Code Files",
    # Audio & Video
    ".mp3": "Audio/Video Files",
    ".wav": "Audio/Video Files",
    ".flac": "Audio/Video Files",
    ".mp4": "Audio/Video Files",
    ".mkv": "Audio/Video Files",
    ".avi": "Audio/Video Files",
    ".mov": "Audio/Video Files",
    # Archives
    ".zip": "Archive Files",
    ".rar": "Archive Files",
    ".7z": "Archive Files",
    ".tar": "Archive Files",
    ".gz": "Archive Files",
    # Executables
    ".exe": "Executable Files",
    ".msi": "Executable Files",
    ".dll": "Executable Files",
    ".bin": "Executable Files",
}

# Broad storage-analysis categories requested for storage statistics & charts
STORAGE_CATEGORY_ORDER = (
    "Images",
    "Videos",
    "Documents",
    "Audio",
    "Archives",
    "Others",
)

STORAGE_CATEGORIES = {
    # Images
    ".png": "Images",
    ".jpg": "Images",
    ".jpeg": "Images",
    ".gif": "Images",
    ".bmp": "Images",
    ".svg": "Images",
    ".webp": "Images",
    ".ico": "Images",
    ".tif": "Images",
    ".tiff": "Images",
    ".heic": "Images",
    ".raw": "Images",
    # Videos
    ".mp4": "Videos",
    ".mkv": "Videos",
    ".avi": "Videos",
    ".mov": "Videos",
    ".wmv": "Videos",
    ".flv": "Videos",
    ".webm": "Videos",
    ".m4v": "Videos",
    ".mpeg": "Videos",
    ".mpg": "Videos",
    # Documents
    ".pdf": "Documents",
    ".doc": "Documents",
    ".docx": "Documents",
    ".odt": "Documents",
    ".rtf": "Documents",
    ".txt": "Documents",
    ".md": "Documents",
    ".xls": "Documents",
    ".xlsx": "Documents",
    ".csv": "Documents",
    ".ppt": "Documents",
    ".pptx": "Documents",
    ".ods": "Documents",
    ".odp": "Documents",
    ".epub": "Documents",
    ".tex": "Documents",
    # Audio
    ".mp3": "Audio",
    ".wav": "Audio",
    ".flac": "Audio",
    ".aac": "Audio",
    ".ogg": "Audio",
    ".wma": "Audio",
    ".m4a": "Audio",
    ".opus": "Audio",
    # Archives
    ".zip": "Archives",
    ".rar": "Archives",
    ".7z": "Archives",
    ".tar": "Archives",
    ".gz": "Archives",
    ".bz2": "Archives",
    ".xz": "Archives",
    ".tgz": "Archives",
    ".iso": "Archives",
    ".cab": "Archives",
}


def format_size(size_bytes):
    """
    Convert a file size in bytes into a human-readable string
    using Bytes, KB, MB, or GB (and TB if very large).
    """
    if size_bytes is None or size_bytes < 0:
        return "N/A"

    if size_bytes < 1024:
        return f"{size_bytes} Bytes"

    units = ["KB", "MB", "GB", "TB"]
    value = float(size_bytes)
    for unit in units:
        value /= 1024.0
        if value < 1024.0 or unit == "TB":
            return f"{value:.2f} {unit}"

    return f"{size_bytes} Bytes"


def format_timestamp(timestamp):
    """
    Convert a POSIX timestamp (float) into a consistent readable date string.
    Returns 'N/A' if the timestamp is unavailable or invalid.
    """
    if timestamp is None:
        return "N/A"
    try:
        dt = datetime.fromtimestamp(timestamp)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except (OSError, OverflowError, ValueError):
        return "N/A"


def get_creation_timestamp(stat_result):
    """
    Retrieve file creation time across operating systems where available.

    OS Concept Note:
    - Windows NTFS tracks file creation time directly (st_birthtime in newer
      Python versions, or st_ctime on Windows).
    - Linux/POSIX filesystems traditionally expose st_ctime as inode metadata
      change time rather than creation time, though newer kernels/Python may
      provide st_birthtime.
    """
    if stat_result is None:
        return None

    birthtime = getattr(stat_result, "st_birthtime", None)
    if birthtime is not None:
        return birthtime

    # On Windows, st_ctime represents creation time in older Python builds
    if os.name == "nt":
        return getattr(stat_result, "st_ctime", None)

    return None


def get_file_type_label(filename, is_dir=False):
    """Return a readable file type description based on whether it is a folder or extension."""
    if is_dir:
        return "Folder"

    ext = Path(filename).suffix.lower()
    if not ext:
        return "File"

    specific_labels = {
        ".pdf": "PDF Document",
        ".txt": "Text File",
        ".py": "Python Script",
        ".docx": "Word Document",
        ".doc": "Word Document",
        ".xlsx": "Excel Spreadsheet",
        ".csv": "CSV File",
        ".png": "PNG Image",
        ".jpg": "JPEG Image",
        ".jpeg": "JPEG Image",
        ".gif": "GIF Image",
        ".zip": "ZIP Archive",
        ".exe": "Executable",
        ".json": "JSON File",
        ".html": "HTML File",
        ".md": "Markdown File",
    }
    if ext in specific_labels:
        return specific_labels[ext]

    return f"{ext[1:].upper()} File"


def categorize_extension(extension):
    """Map an extension (e.g. '.pdf') to a broad file type category for statistics."""
    if not extension:
        return "Other Files"
    return EXTENSION_CATEGORIES.get(extension.lower(), "Other Files")


def categorize_storage_type(extension):
    """
    Map an extension to one of the 6 core storage categories:
    Images, Videos, Documents, Audio, Archives, or Others.
    """
    if not extension:
        return "Others"
    return STORAGE_CATEGORIES.get(extension.lower(), "Others")


def is_valid_directory(path):
    """Check safely if a path exists and is an accessible directory."""
    if not path:
        return False
    try:
        return os.path.isdir(path)
    except OSError:
        return False


def open_in_file_explorer(target_path):
    """
    Open the operating system's file explorer showing the target folder
    or highlighting the target file.
    """
    normalized = os.path.normpath(target_path)
    if not os.path.exists(normalized):
        raise FileNotFoundError(f"Path does not exist: {normalized}")

    system_name = platform.system()
    if system_name == "Windows":
        if os.path.isfile(normalized):
            subprocess.Popen(["explorer", "/select,", normalized])
        else:
            os.startfile(normalized)
    elif system_name == "Darwin":
        if os.path.isfile(normalized):
            subprocess.Popen(["open", "-R", normalized])
        else:
            subprocess.Popen(["open", normalized])
    else:
        folder = normalized if os.path.isdir(normalized) else os.path.dirname(normalized)
        subprocess.Popen(["xdg-open", folder])
