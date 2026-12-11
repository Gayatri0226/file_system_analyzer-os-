"""
report_generator.py
Exports file analysis results to a CSV file using Python's standard csv module.
"""

import csv
import io


CSV_HEADERS = [
    "File Name",
    "File Type",
    "File Size",
    "Modified Date",
    "Permissions",
    "File Path",
]


def rows_to_csv_bytes(headers, rows):
    """Serialize tabular headers and rows to UTF-8 BOM CSV bytes."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return buf.getvalue().encode("utf-8-sig")


def export_entries_to_csv(entries, output_path):
    """
    Write a list of FileEntry objects to a CSV file at output_path.
    Uses UTF-8 with BOM ('utf-8-sig') so spreadsheet apps on Windows
    open special characters cleanly.

    Returns:
        int: Number of exported rows.
    """
    if not output_path:
        raise ValueError("Output file path cannot be empty.")

    count = 0
    with open(output_path, mode="w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(CSV_HEADERS)

        for entry in entries:
            writer.writerow(
                [
                    entry.name,
                    entry.file_type,
                    entry.size_display,
                    entry.modified_display,
                    entry.permissions_display,
                    entry.path,
                ]
            )
            count += 1

    return count
