# Keystroke Queuing - Install Tasks
# Copyright (C) 2024-2026 Keystroke Queuing Contributors
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

"""
Post-installation tasks for the Keystroke Queuing add-on.

Copies the default keystrokeQueuing.cfg to the NVDA user configuration
directory if one does not already exist, so users can customise it
without modifying the add-on's bundled copy.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def onInstall() -> None:
    """Called by NVDA after the add-on is installed."""
    import config as nvdaConfig

    cfg_filename = "keystrokeQueuing.cfg"

    # Source: the default config shipped inside the add-on package
    addon_dir = Path(__file__).parent
    source_cfg = addon_dir / "globalPlugins" / "keystrokeQueuing" / cfg_filename

    # Destination: NVDA user configuration directory
    dest_cfg = Path(nvdaConfig.getUserDefaultConfigPath()) / cfg_filename

    if not dest_cfg.is_file() and source_cfg.is_file():
        try:
            shutil.copy2(str(source_cfg), str(dest_cfg))
        except OSError:
            pass  # Non-fatal; the add-on will fall back to its bundled copy
