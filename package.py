#!/usr/bin/env python3
"""
Build script for the Keystroke Queuing NVDA add-on.

Creates a .nvda-addon file (which is a ZIP archive) from the addon/ directory.
This script does NOT require SCons — it is a standalone alternative for quick packaging.

Usage:
    python package.py

Output:
    keystrokeQueuing-<version>.nvda-addon
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

ADDON_DIR = Path(__file__).parent / "addon"
OUTPUT_DIR = Path(__file__).parent

# Patterns to exclude from the archive
EXCLUDE_PATTERNS = {
    "__pycache__",
    "*.pyc",
    "*.pyo",
    ".git",
    ".gitignore",
}


def should_exclude(path: Path) -> bool:
    """Return True if the path should be excluded from the archive."""
    for part in path.parts:
        if part == "__pycache__":
            return True
    return any(path.match(pat) for pat in EXCLUDE_PATTERNS)


def get_version() -> str:
    """Extract the version from addon/manifest.ini."""
    manifest = ADDON_DIR / "manifest.ini"
    text = manifest.read_text(encoding="utf-8")
    match = re.search(r"^version\s*=\s*(.+)$", text, re.MULTILINE)
    if match:
        return match.group(1).strip()
    return "0.0.0"


def build() -> Path:
    """Build the .nvda-addon archive and return its path."""
    version = get_version()
    output_name = f"keystrokeQueuing-{version}.nvda-addon"
    output_path = OUTPUT_DIR / output_name

    print(f"Building {output_name} from {ADDON_DIR} ...")

    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(ADDON_DIR.rglob("*")):
            if file_path.is_dir():
                continue
            rel = file_path.relative_to(ADDON_DIR)
            if should_exclude(rel):
                continue
            print(f"  + {rel}")
            zf.write(file_path, rel)

    print(f"\nDone! Created: {output_path}")
    print(f"Size: {output_path.stat().st_size:,} bytes")
    return output_path


if __name__ == "__main__":
    build()
