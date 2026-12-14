# Changelog

All notable changes to the **instantAccess** add-on will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Keep instant Access mode open per item (text snippet chaining)**: Each item now has a **Keep instant Access mode open after this item runs** checkbox. When enabled, running the item keeps instant Access mode active so you can press another shortcut right away (press `Escape` or `NVDA+E`, switch to another application, or run an item without this option to close the layer). Consecutive text snippet insertions in the same layer session automatically insert a separating space when neither side already has whitespace and the next snippet does not start with attaching punctuation.
- **Dedicated Arabic and English changelogs**: Added a separate Arabic changelog at `addon/doc/ar/changelog.md` alongside the English `changelog.md`. Both are compiled into HTML inside the add-on package and linked directly from each language's user guide.
- **Running and installed program picker**: A filterable **Select program…** dialog in Program actions and **Choose app…** in app restrictions load running and installed Windows programs in the background (matching NVDA's real app names, including UWP/Store windows) so you can pick without typing paths or executable names by hand.
- **Immediate shortcut conflict warnings**: Capturing a shortcut now checks conflicts right away — blocking clashes with existing items (naming conflicting apps and noting disabled items) and warning about active global/app-specific overlaps or layer browsing keys using the live browsing setting.
- **Windows shell and Microsoft Store targets**: Program actions now accept and launch `shell:` targets (such as `shell:AppsFolder\...`), custom URI schemes (such as `ms-settings:` or `tel:`), and `.lnk` shortcuts via Windows shell execution while preserving shortcut working directories and rejecting unsupported administrator elevation on virtual targets.

### Changed
- **Text snippets default to Paste**: New text snippets created in the dialog now default to **Paste** instead of **Type the text**; typing remains available, and existing or legacy items without an explicit action keep **Type the text**.
- **Stay in Instant Access mode on unassigned keys**: Pressing a key with no item, a key restricted to another program, or `Enter` before selecting an item while browsing now announces a clear message and keeps Instant Access mode open so you can press another key right away.
- **Smarter dates and line breaks**: Inserting a text snippet starting or ending with `{date}` next to existing text (or replacing a selection) adds a separating space automatically. Multi-line snippets turn line breaks into spaces in single-line inputs, and **Type the text** uses `Shift+Enter` in messaging apps such as Telegram and WhatsApp (including the Store app).
- **Clearer launch errors**: Failing to open a website, program, folder or file now speaks the specific reason (empty path, missing folder or program, access denied, administrator permission required, or no associated application).

### Fixed
- **No stray shortcuts while typing or pasting**: Instant Access mode now closes before an item starts running, and keys injected by the add-on run safely inside NVDA's `ignoreInjection` context so they never trigger shortcuts, launch the browser, or leave `ignoreInjected` stuck on errors.
- **No stuck Ctrl key after pasting**: Clipboard paste now runs clipboard access on NVDA's GUI thread, waits briefly for held modifiers (for keystrokes too), sends `Ctrl+V` atomically with `SendInput`, retries brief clipboard locks off the main thread, and releases stuck left/right `Ctrl` keys explicitly.
- **Arabic and English keyboard layouts**: Shortcuts are validated, captured, and matched by physical key rather than the layout character (following standard US positions for punctuation keys), so letters and punctuation keys work the same under Arabic and English layouts.
- **Windows key during keystroke recording and shortcut capture**: On NVDA 2025.1 and later, capturing shortcuts or recording keystrokes with **Add keystroke** blocks `Windows` and `Alt` presses from opening the Start menu or system shortcuts while the dialog is active and records `Windows` combinations cleanly.
- **Keystrokes**: Right Ctrl and Right Alt are now sent as themselves, not as other keys, and keypad keys such as `numpad1` and `num 1` press the keypad key, not the number row. Keypad keys can now be recorded, and a shortcut taken from a keypad key gets the same name NVDA uses. Thanks to Cary Rowen.
- **Website addresses**: An address with a port, such as `localhost:8080`, now opens. Before, it was not treated as a website address.
- **Settings files**: A settings file saved by an editor that adds a hidden mark (BOM) at its start now loads and imports. Before, it was treated as damaged.

## [2026.7] - 2026-11-09

### Before you update
- **Text with braces**: Text snippets, website addresses and program arguments now understand variables. If one of your items contains `{date}`, `{time}`, `{clipboard}`, `{selection}`, `{file}` or `{folder}`, that word is now replaced when the item runs, and `{{` now gives `{`. Check such items after updating.

### Added
- **Variables**: Text snippets, website addresses and program arguments can use the date, the time, the clipboard text, the selected text, and the selected file or open folder in File Explorer. The new "Insert variable" button adds them for you. For example, one key can search Google for the words you selected.
- **Find and run items from the list**: The list that `F1` or `H` opens in Instant Access mode now has a filter. Type a word to find an item by name, shortcut, app or action, then press `Enter` to run it. This list needs browsing turned on in the add-on settings.
- **Stop a running item**: Press `NVDA+E` while an item or a test is running to stop it and drop any items waiting to run.
- **Record keystrokes**: In a keystrokes action, the "Add keystroke" button records the keys you press, one line each, until you press `Escape`. A key pressed several times in a row becomes one line, such as `down 3`, and `Ctrl`, `Alt` or `Shift` pressed alone is recorded too.
- **Several apps for one item**: The app field takes several names separated by commas, such as `notepad, winword`.
- **Merge when importing**: After you choose a settings file, you can replace everything or merge. Merging adds the items that have a new name and a free shortcut, keeps your settings, and tells you how many were added and skipped.
- **Turn an item off**: Untick "Enabled" in an item to stop using it without deleting it. The settings list marks it as disabled.
- **Reorder your items**: In the settings list, press `Ctrl+Up` or `Ctrl+Down` to move the selected item.
- **Filter the settings list**: Type in the new Filter field to find items by name.
- **Announce the item name or not**: A new option turns off speaking an item's name when it runs, for all items. Each item can also follow this option, always announce, or never announce.
- **Run as administrator**: A program action can start the program with administrator rights. Windows shows its usual prompt, and if you decline it, the add-on says "Cancelled".

### Changed
- **Your clipboard is kept**: After a text snippet is pasted, the text you had copied before comes back to the clipboard. Only text can be restored.
- **App name filled in for you**: When you tick "Restrict this shortcut to work in certain apps", the app name field is filled with the program you were using before you opened the settings. You can still change it.
- **Shortcut names**: Shortcuts in the settings list, on the Shortcut button and while browsing use the same key names as NVDA's Input Gestures dialog, in your language. They are also correct when a keyboard layout without Latin letters, such as Arabic, is active.
- **Damaged settings file**: If the settings file is damaged and you choose not to restore the backup, you are asked only once until NVDA restarts.
- **New user guide**: The English and Arabic guides were rewritten. They start with your first item, show eight practical examples, and say the same things in both languages.
- **Translations**: The Arabic translation is up to date.

### Fixed
- **Programs found by name**: Names such as `notepad` or `cmd` work again when another add-on, such as the Acapela voices, has changed how NVDA finds programs. Before, the add-on said "File not found".
- **Selecting with Shift in keystrokes**: Keystrokes such as `Shift+End`, `Shift+Home` or `Shift+Down` now select text as they do when you press them yourself. Before, the cursor moved but nothing was selected.
- **Shortcuts with the Windows key**: Items whose shortcut uses the Windows key together with another modifier, such as `Windows+Alt+X`, work reliably again. Before, they could stop working after NVDA restarted.
- **Editing keeps the item's place**: After you edit an item, it stays where it was in the list instead of moving to the end.
- **Testing an item from the settings**: If an item types text or presses keys, the Test button in the settings now asks first and waits 3 seconds, so you can switch to the window you want. Before, the text went into the settings window.
- **Correct number of commands**: When you turn on Instant Access mode, the number you hear counts only the items you can use in the current program.
- **Access keys in the item dialog**: Delete and Move down no longer share `Alt+D`. Move down now uses `Alt+W`.
- **Running NVDA without installing it**: When NVDA runs from the installer before it is installed, the add-on no longer creates a settings file. If you try to save, a message tells you why it cannot.

## [2026.6] - 2026-09-30

### Added
- **Browse your items without remembering shortcuts** ([#19](https://github.com/kamalyaser31/instantAccess/issues/19), [#20](https://github.com/kamalyaser31/instantAccess/issues/20)): In Instant Access mode, use the arrow keys or `Tab` to hear your items one by one, then press `Enter` to run the one you want. Press `F1` or `H` to see a list of all your items. This is off by default: turn it on in the add-on settings, where you can also choose how items are announced and in what order.

### Changed
- **User guide**: Browsing is explained in the English, Arabic, and Chinese guides, and several examples in the English guide were corrected and made easier to follow.
- **Translations**: The Arabic translation is fully up to date.

### Fixed
- **Safer settings**: If your settings file is damaged or missing, the add-on can restore it from the backup, and your items and backup are no longer lost when something goes wrong.
- **Checked imports**: A damaged or invalid settings file is refused instead of being imported with items missing.
- **One item at a time**: When you run several items quickly, they now run one after another, so text and keystrokes no longer get mixed up.
- **NVDA commands and "Stop on error"**: An item now waits for each NVDA command to finish, and "Stop on error" works correctly when a command, keystroke, or website fails.
- **No more stuck keys**: Keys like `Shift` or `Ctrl` are no longer left pressed if typing fails or is interrupted.
- **Batch files**: `.bat` and `.cmd` files in folders with spaces in their names now run correctly.
- **Dialogs**: What you typed is kept if saving fails, the NVDA command list remembers your choice, and action delays are respected when you test an action.

## [2026.5] - 2026-09-20

### Added
- **Item Duplication**: Added a `Duplicate` button in the main Settings Panel to clone existing items with all their actions and settings under an auto-incremented unique name (`Name (copy)`), clearing the shortcut to avoid immediate conflict.
- **Individual Action Testing**: Added a `Test` button inside the Action Dialog to test single actions directly. Keystrokes and typing actions include an automated 3-second preparation delay and confirmation prompt to allow blind users to switch (`Alt+Tab`) to the target window safely.
- **Stop on Error Execution**: Added a dedicated option for multi-action items to immediately abort remaining actions in the sequence if any action fails.
- **Keyboard Ergonomics**:
  - Pressing `Enter` on an item in the Settings Panel immediately opens the edit dialog.
  - Pressing `Delete` on an item or action opens a confirmation dialog to delete it.
  - Pressing `Ctrl+Up` / `Ctrl+Down` reorders actions inside the item dialog.
- **Enhanced System Integration**:
  - Automatic lookup of executables found in the system `PATH` (e.g. `cmd`, `notepad`, `calc`, `code`) via `shutil.which`.
  - Native execution support for batch files (`.bat` and `.cmd`) using Windows shell dispatching.
  - Support for custom URI schemes (e.g. `mailto:`, `ms-settings:`) without prepending default web schemes.
  - Automatic stripping of surrounding double and single quotes from paths upon saving and execution.
- **Non-blocking Path Validation**: Added an accessible confirmation prompt when saving an action if the path is not found on disk or in `PATH`, allowing the user to proceed or revise.
- **Safe Settings Import/Export**:
  - Added a confirmation prompt before importing settings to prevent accidental overwrites of existing configurations.
  - Added accessible notifications upon successful import and export.
- **Disaster Recovery & Atomic Configuration**:
  - Implemented atomic file saving (`.tmp` file creation followed by atomic replacement) to prevent file corruption during unexpected power loss.
  - Automatic backup creation (`config.json.bak`) upon every successful configuration save.
  - Startup corruption detection with a recovery dialog offering to restore the backup automatically.
- **Native Arabic Documentation**: Added `addon/doc/ar/readme.md` so that localized HTML documentation (`readme.html`) is compiled automatically by SCons during builds.

### Changed
- **Settings Panel Column**: Renamed Column 3 from "Path" to "Details" to accurately represent multi-action summaries.
- **Action Dialog Label**: Clarified the delay label to "Delay before executing this action (seconds)".
- **Modernized Build Infrastructure**: Upgraded to official NVDA `addonTemplate` 2025/2026 standards, adopting PEP 735 dependency groups in `pyproject.toml`, `uv`, `prek.toml` for ultra-fast Git hooks, and modern GitHub Actions workflows.
- **Vendored Library Cleanup**: Streamlined the vendored `keyboard` library by removing unused non-Windows platform code (`_darwinkeyboard.py`, `_nixkeyboard.py`, etc.) and test suites, significantly reducing add-on size.
- **POSIX Code Elimination**: Purged dead POSIX/Darwin fallback code from `executor.py`.

### Fixed
- **Entrypoint Export**: Fixed critical `GlobalPlugin` export in `instantAccess.py` ensuring NVDA discovers and loads the plugin reliably.
- **Resource Management**: Properly cleared `configManager` references, UI callbacks, and running executor threads upon plugin termination.
- **Empty App Name Feedback**: Spoke an accessible error message when the current application name cannot be determined via `NVDA+Shift+E`.
- **Localization Correction**: Corrected an erroneous translation for app restriction in the Arabic `.po` catalog.

## [2026.4] - 2026-07-07

### Added
- **Keystrokes Macro Simulation**: Added simulation of keystroke sequences with custom intervals, allowing screen reader users to automate keyboard navigation workflows.
- **Documentation**: Added complete user guides and macro examples for the Keystrokes feature in English and Arabic documentation.

### Changed
- **Code Quality**: Refactored core modules (`plugin.py`, `executor.py`, `item_dialog.py`) to eliminate code duplication and align with clean code standards.

## [2026.3] - 2026-05-07

### Added
- Official release update.
- Fully updated the Arabic user guide to provide clearer instructions and information.

### Fixed
- **Add-on Loading**: Resolved a critical issue that prevented the add-on from loading correctly in certain NVDA environments.

### Changed
- Internal stability refinements and cleanup to ensure smoother performance.
