"""
main.py
Entry point for the File System Analyzer desktop application.
Initializes the Tkinter root window, connects the GUI controller,
and starts the main event loop.
"""

import os
import sys
import tkinter as tk
from tkinter import messagebox

# Ensure the project directory is on sys.path even when launched as a module
# (e.g., `python -m FileSystemAnalyzer.main`) from the parent folder.
APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from gui import FileSystemAnalyzerApp


def main():
    """Initialize and launch the File System Analyzer application."""
    # Set Windows DPI awareness before creating the Tk root window
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    root = tk.Tk()
    app = FileSystemAnalyzerApp(root)

    def _on_close():
        app.cancel_active_task(silent=True)
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", _on_close)

    try:
        root.mainloop()
    except KeyboardInterrupt:
        _on_close()
    except Exception as exc:
        messagebox.showerror("Fatal Application Error", str(exc))


if __name__ == "__main__":
    main()
