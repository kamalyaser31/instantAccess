from site_scons.site_tools.NVDATool.typings import (
	AddonInfo,
	BrailleTables,
	SymbolDictionaries,
	SpeechDictionaries,
)
from site_scons.site_tools.NVDATool.utils import _

# Add-on information variables
addon_info = AddonInfo(
	addon_name="instantAccess",
	addon_summary=_("instant Access"),
	addon_description=_(
		"""A powerful productivity tool to launch websites, files, folders, and programs quickly using a dedicated layer.
	Features include background execution, verbosity levels, command line arguments, and settings import/export."""
	),
	addon_version="2026.8",
	addon_changelog=_(
		"""
- Version 2026.8:
  - Keep the mode open after an item: A new option for each item lets you press another key right away, for example to insert several snippets in a row.
  - Choose a program from a list of running and installed programs, including Microsoft Store apps.
  - You hear at once if a shortcut is already used by another item.
  - Duplicate an action inside an item.
  - Program actions also open Start Menu shortcuts and Windows addresses such as ms-settings:.
  - New text snippets paste by default. Your existing snippets don't change.
  - A key with no item no longer closes the mode, so you can press another one. Escape closes it.
  - If something can't be opened, you hear the reason.
  - Fixed: Inserted text no longer triggers shortcuts, Ctrl no longer stays pressed after pasting, shortcuts work the same on Arabic and English keyboards, right Ctrl, right Alt and number pad keys are sent correctly, and letters such as m no longer open the browser under the Arabic keyboard.
  - Recording keys speaks each key as you press it and keeps right Ctrl, Shift, Alt and Windows.
  - Typed text with several lines is no longer sent line by line in Telegram, and NVDA+E stops working once you remove it in Input gestures.
- Version 2026.7:
  - Find and run items: The list that F1 or H opens, with browsing turned on, now has a filter. Press Enter to run the selected item.
  - Stop a running item: Press NVDA+E while an item or a test is running.
  - Variables: Use the date, the time, the clipboard, the selected text, or the file or folder from File Explorer in snippets, website addresses and program arguments. If your existing text has a variable name in braces, it is now replaced, so check such items after updating.
  - Several apps for one item, and the app name is filled in for you.
  - Reorder items with Ctrl+Up and Ctrl+Down, filter the settings list, and turn items off without deleting them.
  - Choose whether items speak their name when they run.
  - Run programs as administrator, and record keystrokes with a button.
  - Importing can merge new items into your own, and pasting a snippet keeps what you had copied.
  - Fixed: Keystrokes such as Shift+End now select text, editing keeps an item in its place, and shortcuts with the Windows key work after NVDA restarts. Programs such as notepad work again when another add-on changes how NVDA finds programs, and Move down uses Alt+W.
- Version 2026.6:
  - Browse your items: In Instant Access mode, use the arrow keys or Tab to hear your items and Enter to run one; F1 or H lists them all. Turn it on in the add-on settings.
  - Safer settings: A damaged or missing settings file can be restored from the backup, and your items are no longer lost when something goes wrong.
  - One item at a time: Items now run one after another, so text and keystrokes no longer get mixed up.
  - NVDA commands finish before the next action starts, and "Stop on error" now works correctly.
  - Keys like Shift or Ctrl are no longer left pressed if typing fails.
  - Batch files in folders with spaces in their names now run correctly.
  - What you typed in a dialog is kept if saving fails.
- Version 2026.5:
  - Item Duplication: Easily clone items with all actions and settings via a new Duplicate button.
  - Action Testing: Test actions in isolation with automatic 3-second preparation countdown for typing and keystrokes.
  - Multi-Action Stop on Error: Optional setting to abort remaining actions if an error occurs.
  - System Integration: Support for PATH commands, batch scripts (.bat/.cmd), and custom URI protocols (e.g. mailto:, ms-settings:).
  - Keyboard Ergonomics: Enter to edit item, Delete to delete item/action with confirmation, Ctrl+Up/Down to reorder actions.
  - Safety & Disaster Recovery: Atomic configuration saves, automatic backups (config.json.bak), and corruption recovery prompts.
  - Modernized Tooling: Built with official NVDA addonTemplate standards (PEP 735, uv, prek.toml).
- Version 2026.4:
  - New Feature: Keystrokes macro simulation (allows advanced screen reader users to execute keyboard shortcut sequences with custom delays).
  - Code Quality: Refactored core modules to improve maintainability and clean up code duplication.
  - Documentation: Updated the documentation to detail the new Keystrokes feature and format.
- Version 2026.3: Official release update.
  - Add-on Loading Fix: Resolved a critical issue that prevented the add-on from loading correctly in certain NVDA environments.
  - Documentation Updates: Fully updated the Arabic user guide to provide clearer instructions and information.
  - General Stability: Internal refinements and cleanup to ensure smoother performance."""
	),
	addon_author="Kamal Yaser <kamalyaser31@gmail.com>",
	addon_url="https://github.com/kamalyaser31/instantAccess",
	addon_sourceURL="https://github.com/kamalyaser31/instantAccess",
	addon_docFileName="readme.html",
	addon_minimumNVDAVersion="2024.1.0",
	addon_lastTestedNVDAVersion="2026.1.0",
	addon_updateChannel=None,
	addon_license="GPL v2",
	addon_licenseURL="https://www.gnu.org/licenses/gpl-2.0.html",
)
pythonSources = ["addon/**/*.py"]
i18nSources: list[str] = pythonSources + ["buildVars.py"]
# Running the tests creates __pycache__ folders under addon/; never pack them.
excludedFiles: list[str] = ["*.pyc", "__pycache__/*"]
baseLanguage: str = "en"
markdownExtensions: list[str] = []
brailleTables: BrailleTables = {}
symbolDictionaries: SymbolDictionaries = {}
speechDictionaries: SpeechDictionaries = {}
