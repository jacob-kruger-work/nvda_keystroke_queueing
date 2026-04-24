# Keystroke Queuing - NVDA Global Plugin
# Copyright (C) 2024-2026 Keystroke Queuing Contributors
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

"""
Keystroke Queuing global plugin for NVDA 2026 (Python 3.12, 64-bit).

Allows users to define named sequences of keystrokes, mouse actions,
and text input in a configuration file (keystrokeQueuing.cfg), then
execute them via a single hotkey (default: NVDA+Shift+Q).
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import addonHandler
import globalPluginHandler
import gui
import gui.settingsDialogs
import inputCore
import keyboardHandler
import tones
import ui
import wx
from scriptHandler import script

# Initialize add-on translations
addonHandler.initTranslation()

log = logging.getLogger(__name__)

# Module-level reference so the settings panel can trigger a config reload
_globalPlugin_instance: GlobalPlugin | None = None

# ------------------------------------------------------------------
# Configuration file helpers (shared by plugin and settings panel)
# ------------------------------------------------------------------

_CFG_FILENAME: str = "keystrokeQueuing.cfg"


def _get_user_config_path() -> Path:
    """Return the path to the user-level configuration file."""
    import config as nvdaConfig

    return Path(nvdaConfig.getUserDefaultConfigPath()) / _CFG_FILENAME


def _get_config_path() -> Path:
    """Return the effective config path (user copy preferred, then bundled)."""
    user_cfg = _get_user_config_path()
    if user_cfg.is_file():
        return user_cfg
    return Path(__file__).parent / _CFG_FILENAME


# ------------------------------------------------------------------
# Settings panel for NVDA → Preferences → Settings
# ------------------------------------------------------------------


class KeystrokeQueuingSettingsPanel(gui.settingsDialogs.SettingsPanel):
    """Panel shown under NVDA → Preferences → Settings for editing the cfg file."""

    # Translators: Title of the settings panel in NVDA preferences
    title = _("Keystroke Queuing")

    # Reference help text shown above the editor
    _HELP_TEXT: str = (
        "Edit your keystroke queuing commands below.\n"
        "Format: name=keystroke|delay||keystroke|delay||...\n"
        "Lines starting with # are comments.\n"
        "Changes are saved when you press OK or Apply."
    )

    def makeSettings(self, settingsSizer: wx.BoxSizer) -> None:  # noqa: N802
        """Build the panel UI."""
        helper = gui.guiHelper.BoxSizerHelper(self, sizer=settingsSizer)

        # Translators: Label for the help text shown above the config editor
        helper.addItem(wx.StaticText(self, label=_(self._HELP_TEXT)))

        # Multi-line text control for editing the config file
        self._configEditor = helper.addItem(
            wx.TextCtrl(
                self,
                style=wx.TE_MULTILINE | wx.TE_DONTWRAP | wx.HSCROLL,
                size=(600, 350),
            )
        )
        self._configEditor.SetFont(
            wx.Font(
                10,
                wx.FONTFAMILY_TELETYPE,
                wx.FONTSTYLE_NORMAL,
                wx.FONTWEIGHT_NORMAL,
            )
        )

        # Load current config content into the editor
        self._load_config_text()

    def _load_config_text(self) -> None:
        """Read the config file and populate the text control."""
        cfg_path = _get_config_path()
        try:
            content = cfg_path.read_text(encoding="utf-8")
        except Exception:
            content = ""
        self._configEditor.SetValue(content)

    def onSave(self) -> None:  # noqa: N802
        """Called when the user presses OK or Apply in the settings dialog."""
        content = self._configEditor.GetValue()
        dest = _get_user_config_path()
        try:
            dest.write_text(content, encoding="utf-8")
        except Exception as exc:
            log.error("Failed to save config: %s", exc)
            gui.messageBox(
                # Translators: Error message when saving the config file fails
                _("Failed to save configuration file:\n%s") % exc,
                # Translators: Title of the error dialog
                _("Keystroke Queuing — Error"),
                wx.OK | wx.ICON_ERROR,
            )
            return

        # Reload the configuration in the running plugin instance
        if _globalPlugin_instance is not None:
            _globalPlugin_instance._commands.clear()
            _globalPlugin_instance._load_error = None
            _globalPlugin_instance._load_config()
            log.info(
                "Settings panel saved & reloaded %d command(s).",
                len(_globalPlugin_instance._commands),
            )


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    """Global plugin providing keystroke queue execution from a config file."""

    # Path to the configuration file (resolved relative to this module's directory)
    _CFG_FILENAME: str = _CFG_FILENAME

    def __init__(self) -> None:
        super().__init__()
        global _globalPlugin_instance
        _globalPlugin_instance = self
        self._commands: dict[str, str] = {}
        self._load_error: str | None = None
        self._commands_list_dialog = None
        self._load_config()

        # Register the settings panel
        gui.settingsDialogs.NVDASettingsDialog.categoryClasses.append(
            KeystrokeQueuingSettingsPanel
        )

    def terminate(self) -> None:
        """Clean up when the plugin is unloaded."""
        global _globalPlugin_instance
        _globalPlugin_instance = None

        # Unregister the settings panel
        try:
            gui.settingsDialogs.NVDASettingsDialog.categoryClasses.remove(
                KeystrokeQueuingSettingsPanel
            )
        except ValueError:
            pass

        super().terminate()

    def _get_config_path(self) -> Path:
        """Return the path to the configuration file.

        The config file is looked up in the following order:
        1. NVDA user configuration directory (so users can customise it).
        2. Alongside this module (the default shipped with the add-on).
        """
        return _get_config_path()

    def _load_config(self) -> None:
        """Parse the simple ``name=commands`` configuration file."""
        cfg_path = self._get_config_path()
        if not cfg_path.is_file():
            self._load_error = (
                f"Configuration file not found: {cfg_path}"
            )
            log.warning(self._load_error)
            return

        try:
            with cfg_path.open("r", encoding="utf-8") as fh:
                for line_no, raw_line in enumerate(fh, start=1):
                    line = raw_line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if "=" not in line:
                        log.warning(
                            "Skipping malformed line %d in %s: %r",
                            line_no,
                            cfg_path,
                            line,
                        )
                        continue
                    name, _, value = line.partition("=")
                    self._commands[name.strip()] = value.strip()
        except Exception as exc:
            self._commands.clear()
            self._load_error = str(exc)
            log.error("Failed to load config %s: %s", cfg_path, exc)

    # ------------------------------------------------------------------
    # Scripts
    # ------------------------------------------------------------------

    @script(
        # Translators: Category for keystroke queuing commands in NVDA input gestures dialog
        category=_("Keystroke Queuing"),
        # Translators: Description shown in NVDA input gestures dialog
        description=_("Show the list of configured keystroke queues and execute the selected one"),
        gesture="kb:NVDA+shift+q",
    )
    def script_offerQueuedCommands(self, gesture) -> None:  # noqa: N802
        """Present a dialog listing all configured command queues."""
        import gui
        import wx

        tones.beep(440, 200)

        if self._load_error is not None:
            # Translators: Spoken when the config file could not be loaded
            ui.message(_("Keystroke Queuing error: %s") % self._load_error)
            return

        if not self._commands:
            # Translators: Spoken when no command queues are configured
            ui.message(_("No command queues configured."))
            return

        command_names = list(self._commands.keys())

        def _show_dialog() -> None:
            dlg = wx.SingleChoiceDialog(
                gui.mainFrame,
                # Translators: Prompt inside the queue selection dialog
                _("Select a command queue to execute:"),
                # Translators: Title of the queue selection dialog
                _("Keystroke Queuing"),
                command_names,
                wx.CHOICEDLG_STYLE,
            )
            gui.runScriptModalDialog(
                dlg,
                callback=lambda result: self._on_queue_selected(result, dlg),
            )

        wx.CallAfter(_show_dialog)

    @script(
        # Translators: Category for keystroke queuing commands in NVDA input gestures dialog
        category=_("Keystroke Queuing"),
        # Translators: Description shown in NVDA input gestures dialog
        description=_("Reload the keystroke queuing configuration file"),
        gesture="kb:NVDA+control+shift+q",
    )
    def script_reloadConfig(self, gesture) -> None:  # noqa: N802
        """Reload the configuration file without restarting NVDA."""
        self._commands.clear()
        self._load_error = None
        self._load_config()
        if self._load_error:
            # Translators: Spoken after a failed config reload
            ui.message(_("Keystroke Queuing: reload failed — %s") % self._load_error)
        else:
            # Translators: Spoken after a successful config reload
            ui.message(
                _("Keystroke Queuing: reloaded %d command queue(s).")
                % len(self._commands)
            )

    # ------------------------------------------------------------------
    # Queue execution
    # ------------------------------------------------------------------

    def _on_queue_selected(self, result: int, dlg) -> None:
        """Handle the user's selection from the command-queue dialog."""
        import wx

        if result != wx.ID_OK:
            return

        choice = dlg.GetStringSelection()
        # Translators: Spoken when a queue is selected (name of the queue)
        ui.message(_("Executing: %s") % choice)

        raw_commands = self._commands.get(choice, "")
        if not raw_commands:
            return

        time.sleep(0.3)
        self._execute_queue(raw_commands)
        # Translators: Spoken when queue execution finishes
        ui.message(_("Done."))

    def _execute_queue(self, raw_commands: str) -> None:
        """Parse and execute a ``||``-separated command string."""
        import gui
        import wx

        import winUser

        steps = raw_commands.split("||")
        for step in steps:
            parts = step.split("|")
            keystroke = parts[0].strip()
            delay = float(parts[1]) if len(parts) > 1 else 0.0

            self._execute_step(keystroke, delay)

    def _execute_step(self, keystroke: str, delay: float) -> None:
        """Execute a single step inside a command queue."""
        import wx

        import winUser

        # --- Mouse move ---------------------------------------------------
        if keystroke.startswith("mouseMove"):
            coords_str = keystroke.removeprefix("mouseMove")
            parts = coords_str.split("*")
            if len(parts) != 2:
                log.warning("Invalid mouseMove syntax: %r", keystroke)
                time.sleep(delay)
                return

            current_x, current_y = wx.GetMousePosition()
            raw_x, raw_y = parts[0], parts[1]

            x = self._resolve_coordinate(raw_x, current_x)
            y = self._resolve_coordinate(raw_y, current_y)

            winUser.setCursorPos(x, y)
            time.sleep(delay)
            return

        # --- Mouse click --------------------------------------------------
        if keystroke == "mouseClick":
            import winUser

            winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, None, None)
            winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, None, None)
            time.sleep(delay)
            return

        # --- Mouse double-click -------------------------------------------
        if keystroke == "mouseDoubleClick":
            import winUser

            for clickIndex in range(2):
                winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, None, None)
                winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, None, None)
            time.sleep(delay)
            return

        # --- Tell-me (message box) ----------------------------------------
        if keystroke.startswith("tellMe:"):
            import gui

            message_text = keystroke.removeprefix("tellMe:")
            import wx

            gui.messageBox(message_text, _("Keystroke Queuing"), wx.OK)
            time.sleep(delay)
            return

        # --- Literal text typing (backtick-delimited) ---------------------
        if keystroke.startswith("`") and keystroke.endswith("`") and len(keystroke) > 1:
            text = keystroke[1:-1]
            for ch in text:
                gesture = keyboardHandler.KeyboardInputGesture.fromName(ch)
                inputCore.manager.emulateGesture(gesture)
                time.sleep(0.05)
            time.sleep(delay)
            return

        # --- Regular keystroke --------------------------------------------
        try:
            gesture = keyboardHandler.KeyboardInputGesture.fromName(keystroke)
            inputCore.manager.emulateGesture(gesture)
        except Exception:
            log.error("Failed to emulate keystroke: %r", keystroke, exc_info=True)
        time.sleep(delay)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_coordinate(raw: str, current: int) -> int:
        """Resolve a coordinate value that may be absolute or relative (``+``/``-`` prefix)."""
        raw = raw.strip()
        if raw.startswith("+") or raw.startswith("-"):
            return current + int(raw)
        return int(raw)
