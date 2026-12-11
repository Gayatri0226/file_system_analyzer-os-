"""
permissions.py
Analyzes file and directory permissions using standard OS APIs:
os.access() for effective permissions and os.stat() / stat.filemode() for mode bits.
"""

import os
import platform
import stat


def analyze_permissions(path, stat_result=None):
    """
    Analyze Read, Write, and Execute permissions for a file or directory.

    Returns a dictionary containing:
    - read (bool): Effective read access via os.access(path, os.R_OK)
    - write (bool): Effective write access via os.access(path, os.W_OK)
    - execute (bool): Effective execute/traverse access via os.access(path, os.X_OK)
    - compact (str): Short string for table display, e.g. 'R W -'
    - readable (str): Human-friendly summary, e.g. 'Read, Write'
    - mode_string (str): Symbolic mode string from stat.filemode() (e.g. '-rw-rw-rw-')
    - octal_mode (str): Octal permission bits (e.g. '0o666')
    - platform_note (str): Explanation of Windows vs Linux permission semantics
    """
    read_ok = False
    write_ok = False
    exec_ok = False

    try:
        read_ok = os.access(path, os.R_OK)
        write_ok = os.access(path, os.W_OK)
        exec_ok = os.access(path, os.X_OK)
    except OSError:
        pass

    if stat_result is None:
        try:
            stat_result = os.stat(path)
        except OSError:
            stat_result = None

    mode_string = "Unavailable"
    octal_mode = "N/A"
    if stat_result is not None:
        try:
            mode_string = stat.filemode(stat_result.st_mode)
            octal_mode = oct(stat.S_IMODE(stat_result.st_mode))
        except (AttributeError, OSError, ValueError):
            pass

    compact_parts = [
        "R" if read_ok else "-",
        "W" if write_ok else "-",
        "X" if exec_ok else "-",
    ]
    compact = " ".join(compact_parts)

    labels = []
    if read_ok:
        labels.append("Read")
    if write_ok:
        labels.append("Write")
    if exec_ok:
        labels.append("Execute")
    readable = ", ".join(labels) if labels else "No Access"

    if platform.system() == "Windows":
        platform_note = (
            "Windows Note: os.access() and st_mode reflect basic DOS/NTFS read-only "
            "attributes and C-runtime checks. They do not represent all granular "
            "Windows NTFS Access Control List (ACL) entries."
        )
    else:
        platform_note = (
            "POSIX/Linux Note: os.access() checks effective UID/GID permissions, and "
            "st_mode reflects standard owner/group/other permission bits."
        )

    return {
        "read": read_ok,
        "write": write_ok,
        "execute": exec_ok,
        "compact": compact,
        "readable": readable,
        "mode_string": mode_string,
        "octal_mode": octal_mode,
        "platform_note": platform_note,
    }
