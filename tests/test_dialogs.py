import sys
import types
import unittest
from unittest.mock import Mock, patch

from nvda_stubs import dialogs, gui, wx
from auditcore.command_picker_dialog import NvdaCommandPickerDialog
from auditcore.nvda_commands import NvdaCommand


class DialogTests(unittest.TestCase):
	def test_action_test_preserves_delay_and_uses_shared_queue(self):
		for actionType, textAction, preDelay in (
			("TextSnippets", "type", 3),
			("TextSnippets", "copy", 0),
			("Keystrokes", "type", 3),
		):
			with self.subTest(actionType=actionType, textAction=textAction):
				action = {"type": actionType, "path": "a", "textAction": textAction, "delay": 2}
				dialog = types.SimpleNamespace(validate=Mock(return_value=action), executionQueue=Mock())
				with patch.object(gui, "messageBox", return_value=wx.YES):
					dialogs.InstantAccessActionDialog.onTestAction(dialog, None)
				dialog.executionQueue.submit.assert_called_once_with(
					{"actions": [action], "stopOnError": True}, preDelay=preDelay
				)

	def test_declining_action_test_does_not_queue_it(self):
		dialog = types.SimpleNamespace(
			validate=Mock(return_value={"type": "Keystrokes"}), executionQueue=Mock()
		)
		with patch.object(gui, "messageBox", return_value=wx.NO):
			dialogs.InstantAccessActionDialog.onTestAction(dialog, None)
		dialog.executionQueue.submit.assert_not_called()

	def test_ui_delay_accepts_zero_and_rejects_nonfinite(self):
		with patch.object(gui, "messageBox"):
			for value in ("nan", "inf", "-1", "1e300"):
				self.assertIsNone(
					dialogs.parseDelayField(value, "invalid", "negative")
				)
			self.assertEqual(
				dialogs.parseDelayField("0", "invalid", "negative"), 0
			)

	def test_picker_preserves_selected_command_and_keeps_other_categories_lazy(self):
		dialog = NvdaCommandPickerDialog.__new__(NvdaCommandPickerDialog)
		dialog._isDestroyed = False
		dialog.tree = Mock()
		items = []

		def append(parent, label):
			item = Mock()
			item.GetID.return_value = len(items)
			items.append((label, item))
			return item

		dialog.tree.AppendItem.side_effect = append
		dialog.filterCtrl = Mock()
		dialog.filterCtrl.GetValue.return_value = ""
		dialog.okButton = Mock()
		dialog.commands = [
			NvdaCommand("A", "First", "m", "C", "first"),
			NvdaCommand("B", "Second", "m", "C", "second"),
		]
		dialog.populateTree("m|C|second")
		self.assertEqual(dialog.selectedCommandId, "m|C|second")
		dialog.okButton.Enable.assert_called_with(True)
		self.assertEqual(dialog._populatedCategories, {"B"})
		self.assertNotIn("First", [label for label, item in items])
		dialog.filterCtrl.GetValue.return_value = "no matching command"
		dialog.populateTree(dialog.selectedCommandId)
		self.assertEqual(dialog.selectedCommandId, "")
		dialog.okButton.Enable.assert_called_with(False)

	def test_child_destroy_does_not_cancel_picker(self):
		dialog = NvdaCommandPickerDialog.__new__(NvdaCommandPickerDialog)
		dialog._isDestroyed = False
		timer = dialog._filterCallLater = Mock()
		event = Mock()
		dialog.onDestroy(event)
		self.assertFalse(dialog._isDestroyed)
		timer.Stop.assert_not_called()
		event.GetEventObject.return_value = dialog
		dialog.onDestroy(event)
		self.assertTrue(dialog._isDestroyed)
		timer.Stop.assert_called_once()

	def test_commands_load_on_main_thread_only_while_dialog_lives(self):
		pickerModule = sys.modules["auditcore.command_picker_dialog"]
		dialog = NvdaCommandPickerDialog.__new__(NvdaCommandPickerDialog)
		dialog._isDestroyed = True
		with patch.object(pickerModule, "getAllActiveNvdaCommands") as collect:
			dialog._loadCommands()
		collect.assert_not_called()
		dialog._isDestroyed = False
		dialog.tree = Mock()
		dialog.filterCtrl = Mock()
		dialog.selectedCommandId = ""
		dialog.populateTree = Mock()
		command = NvdaCommand("Cat", "Cmd", "mod", "Cls", "script")
		with patch.object(pickerModule, "getAllActiveNvdaCommands", return_value=[command]):
			dialog._loadCommands()
		self.assertEqual(dialog._commandById, {command.identifier: command})
		dialog.populateTree.assert_called_once_with("")

	def test_settings_filter_narrows_the_list_and_selection_follows_it(self):
		panelModule = sys.modules["auditcore.settings_panel"]
		items = [{"name": "Open Mail"}, {"name": "Notes", "enabled": False}]
		for query, expected in (("MAIL", ["Open Mail"]), ("", ["Open Mail", "Notes"]), ("zzz", [])):
			with self.subTest(query=query):
				panel = types.SimpleNamespace(
					filterCtrl=Mock(GetValue=Mock(return_value=query)),
					configManager=Mock(getItems=Mock(return_value=items)),
					listCtrl=Mock(),
					updateButtons=Mock(),
				)
				panelModule.InstantAccessSettingsPanel.refreshList(panel)
				self.assertEqual([item["name"] for item in panel.items], expected)
				if query and expected:
					panel.listCtrl.Select.assert_called_once_with(0)
				else:
					panel.listCtrl.Select.assert_not_called()

	def test_a_saved_item_clears_a_filter_that_would_hide_it(self):
		panelModule = sys.modules["auditcore.settings_panel"]
		items = [{"name": "Open Mail"}, {"name": "Notes"}]
		panel = types.SimpleNamespace(
			filterCtrl=Mock(GetValue=Mock(return_value="mail")),
			configManager=Mock(getItems=Mock(return_value=items)),
			listCtrl=Mock(),
			updateButtons=Mock(),
		)
		panelModule.InstantAccessSettingsPanel.refreshList(panel, selectName="Notes")
		panel.filterCtrl.ChangeValue.assert_called_once_with("")
		self.assertEqual(len(panel.items), 2)
		panel.listCtrl.Select.assert_called_once_with(1)

	def test_filtered_list_does_not_reorder(self):
		panelModule = sys.modules["auditcore.settings_panel"]
		panel = types.SimpleNamespace(
			getSelectedItem=Mock(return_value={"name": "a"}),
			filterCtrl=Mock(GetValue=Mock(return_value="a")),
			configManager=Mock(),
		)
		panelModule.InstantAccessSettingsPanel._moveSelectedItem(panel, 1)
		panel.configManager.moveItem.assert_not_called()

	def test_settings_test_button_waits_before_typing_items(self):
		panelModule = sys.modules["auditcore.settings_panel"]
		for actions, answer, expected in (
			([{"type": "Keystrokes", "path": "down"}], wx.YES, 3),
			([{"type": "TextSnippets", "path": "a", "textAction": "paste"}], wx.YES, 3),
			([{"type": "TextSnippets", "path": "a", "textAction": "copy"}], wx.NO, 0),
			([{"type": "Keystrokes", "path": "down"}], wx.NO, None),
		):
			with self.subTest(actions=actions, answer=answer):
				item = {"name": "x", "actions": actions}
				panel = types.SimpleNamespace(
					getSelectedItem=Mock(return_value=item), onRunItem=Mock(), listCtrl=Mock()
				)
				with patch.object(gui, "messageBox", return_value=answer):
					panelModule.InstantAccessSettingsPanel.onTest(panel, None)
				if expected is None:
					panel.onRunItem.assert_not_called()
				else:
					panel.onRunItem.assert_called_once_with(item, preDelay=expected)


	def test_insert_variable_menu_and_actions(self):
		dialog = dialogs.InstantAccessActionDialog.__new__(dialogs.InstantAccessActionDialog)
		targetCtrl = Mock()
		targetCtrl.WriteText = Mock()
		targetCtrl.SetFocus = Mock()
		dialog.PopupMenu = Mock()
		dialog.Bind = Mock()

		dialog.onInsertVariable(targetCtrl)
		dialog.PopupMenu.assert_called_once()
		# Check that selecting placeholder writes text and focuses control
		dialog._insertPlaceholder(targetCtrl, "{date}")
		targetCtrl.WriteText.assert_called_once_with("{date}")
		targetCtrl.SetFocus.assert_called_once()

	def test_duplicate_action_adds_an_independent_copy_after_it(self):
		dialog = dialogs.InstantAccessItemDialog.__new__(dialogs.InstantAccessItemDialog)
		dialog.actions = [{"type": "Websites", "path": "a"}, {"type": "Websites", "path": "b"}]
		dialog.actionsList = Mock()
		dialog.actionsList.GetFirstSelected.return_value = 0
		dialog.refreshActionsList = Mock()
		dialog.onDuplicateAction(None)
		self.assertEqual([action["path"] for action in dialog.actions], ["a", "a", "b"])
		dialog.refreshActionsList.assert_called_once_with(selectIndex=1)
		dialog.actions[1]["path"] = "changed"
		self.assertEqual(dialog.actions[0]["path"], "a")

		dialog.actionsList.GetFirstSelected.return_value = -1
		dialog.onDuplicateAction(None)
		self.assertEqual(len(dialog.actions), 3)

	def test_keystroke_recorder_blocks_windows_key_and_unregisters_hook(self):
		import threading

		registered = []
		decider = types.SimpleNamespace(
			register=registered.append,
			unregister=lambda fn: registered.remove(fn) if fn in registered else None,
		)

		def makeRecorder():
			d = dialogs.KeystrokeRecordDialog.__new__(dialogs.KeystrokeRecordDialog)
			d.lines = []
			d._pendingModifier = ""
			d._hookLock = threading.Lock()
			d._rawHookRegistered = False
			d._closed = False
			d._isActive = True
			d._resetRecording()
			d.EndModal = Mock(side_effect=lambda code: d._unregisterRawKeyHook())
			return d

		queued = []
		spoken = []
		originalKeyName = dialogs.keyNameFromVirtualKey

		def nameWithEscape(vkCode, isExtended=False):
			return "escape" if vkCode == 0x1B else originalKeyName(vkCode, isExtended)
		with (
			patch.object(dialogs.inputCore, "decide_handleRawKey", decider, create=True),
			patch.object(wx, "CallAfter", side_effect=lambda fn, *a: queued.append((fn, a))),
			patch.object(dialogs, "isValidKeystroke", return_value=True),
			patch.object(dialogs.ui, "message", side_effect=spoken.append),
			# NVDA names Escape from vkCodes, which these tests do not load.
			patch.object(dialogs, "keyNameFromVirtualKey", side_effect=nameWithEscape),
		):
			dialog = makeRecorder()
			dialog._registerRawKeyHook()
			self.assertEqual(len(registered), 1)

			def keys(*events):
				"""Feed (virtual key, pressed) pairs; every key is kept from NVDA and the system."""
				for vkCode, pressed in events:
					extended = vkCode in (0xA3, 0xA5, 0x5B, 0x5C)
					self.assertFalse(dialog._onRawKeyDecision(vkCode=vkCode, extended=extended, pressed=pressed))
				for fn, args in queued:
					fn(*args)
				queued.clear()

			cases = (
				# Modifiers in the order pressed, and a held E repeats nothing.
				(((0xA2, 1), (0x5B, 1), (0x45, 1), (0x45, 1), (0x45, 0), (0x5B, 0), (0xA2, 0)), ["ctrl+windows+e"]),
				(((0xA2, 1), (0xA2, 1), (0xA2, 0)), ["ctrl"]),
				(((0xA3, 1), (0xA3, 0)), ["right ctrl"]),
				(((0xA2, 1), (0xA1, 1), (0xA1, 0), (0xA2, 0)), ["ctrl+right shift"]),
				(((0xA0, 1), (0x32, 1), (0x32, 0), (0xA0, 0)), ["shift+2"]),
				(((0x45, 1), (0x45, 0), (0x45, 1), (0x45, 0)), ["e 2"]),
				(((0x5B, 1), (0x5B, 0)), ["windows"]),
			)
			for events, expected in cases:
				with self.subTest(expected=expected):
					dialog.lines.clear()
					spoken.clear()
					keys(*[(vk, bool(pressed)) for vk, pressed in events])
					self.assertEqual(dialog.lines, expected)
					self.assertEqual(spoken[-1], expected[-1])

			# Injected keys and keys while another window is active pass through.
			self.assertTrue(dialog._onRawKeyDecision(vkCode=0x45, pressed=True, injected=True))
			dialog._onDialogActivate(Mock(GetActive=Mock(return_value=False)))
			self.assertTrue(dialog._onRawKeyDecision(vkCode=0x5B, extended=True, pressed=True))
			dialog._onDialogActivate(Mock(GetActive=Mock(return_value=True)))

			# Ctrl+Escape is recorded; Escape alone finishes and closes the hook.
			dialog.lines.clear()
			keys((0xA2, True), (0x1B, True), (0x1B, False), (0xA2, False))
			self.assertEqual(dialog.lines, ["ctrl+escape"])
			keys((0x1B, True))
			dialog.EndModal.assert_called_once_with(wx.ID_OK)
			self.assertEqual(registered, [])

	def test_shortcut_capture_takes_complete_shortcuts_from_nvda(self):
		CONTROL, ALT, SHIFT, WINDOWS, INSERT = 0xA2, 0xA4, 0xA0, 0x5B, 0x2D

		def press(vkCode, *modifierNames, isModifier=False):
			return types.SimpleNamespace(
				vkCode=vkCode, isExtended=vkCode == INSERT, isModifier=isModifier, modifierNames=modifierNames, mainKeyName=""
			)

		def capture(*presses):
			dialog = dialogs.ShortcutCaptureDialog.__new__(dialogs.ShortcutCaptureDialog)
			dialog.gestureName, dialog._isActive, dialog._captured = "", True, False
			dialog.EndModal = Mock()
			queued = []
			with patch.object(wx, "CallAfter", side_effect=lambda fn, *a: queued.append((fn, a))):
				for gesture in presses:
					# Every key is kept from NVDA and the system.
					self.assertFalse(dialog._decideExecuteGesture(gesture))
			for fn, args in queued:
				fn(*args)
			return dialog

		insert = press(INSERT, isModifier=True)
		alt = press(ALT, isModifier=True)
		import keyboardHandler

		with patch.object(
			keyboardHandler, "isNVDAModifierKey", side_effect=lambda vk, ext: vk == INSERT, create=True
		):
			for presses, expected in (
				((insert, press(0x45, "NVDA")), "NVDA+e"),
				((insert, press(0x30, "NVDA")), "NVDA+0"),
				((alt, press(0x47, "alt")), "alt+g"),
				((press(WINDOWS, isModifier=True), press(0x45, "windows")), "windows+e"),
				((press(0x47),), "g"),
				# A held key repeats after the shortcut is complete.
				((press(0x47), press(0x47)), "g"),
			):
				with self.subTest(expected=expected):
					dialog = capture(*presses)
					self.assertEqual(dialog.gestureName, expected)
					dialog.EndModal.assert_called_once_with(wx.ID_OK)
					self.assertTrue(dialogs.validateGestureName(expected))

			for presses in (
				(insert,),
				# On a quick second press NVDA treats Insert as a normal key.
				(insert, press(INSERT)),
				(alt,),
				(press(CONTROL, isModifier=True), press(SHIFT, "control", isModifier=True), alt),
			):
				with self.subTest(presses=presses):
					capture(*presses).EndModal.assert_not_called()

			with patch.object(dialogs, "gestureNameFromNvda", return_value="escape"):
				capture(press(0x1B)).EndModal.assert_called_once_with(wx.ID_CANCEL)

			dialog = capture()
			self.assertTrue(dialog._decideExecuteGesture(types.SimpleNamespace(id="braille")))
			dialog._isActive = False
			self.assertTrue(dialog._decideExecuteGesture(press(0x47)))

	def test_shortcut_conflict_warnings_handle_disabled_live_browse_and_multi_app(self):
		items = [
			{"name": "Global G", "gestures": ["kb:g"], "appName": "", "enabled": True},
			{"name": "Disabled Global", "gestures": ["kb:x"], "appName": "", "enabled": False},
			{"name": "Disabled Notepad", "gestures": ["kb:d"], "appName": "notepad", "enabled": False},
			{"name": "Editors E", "gestures": ["kb:e"], "appName": "notepad, winword", "enabled": True},
		]
		configManager = Mock()
		configManager.findGestureMatches.side_effect = lambda g, excludeName="": [
			i for i in items if i["name"] != excludeName and g in i["gestures"]
		]
		# Disk says browseEnabled=False, but live checkbox says True.
		configManager.getSettings.return_value = {"browseEnabled": False}

		dialog = dialogs.InstantAccessItemDialog.__new__(dialogs.InstantAccessItemDialog)
		dialog.configManager = configManager
		dialog.existingItem = None
		dialog.browseEnabled = True

		# Same-scope clash with specific app name listed.
		blocking, warnings = dialog._collectShortcutWarnings("kb:e", "code, winword")
		self.assertIn("Editors E", blocking)
		self.assertIn("winword", blocking)
		self.assertEqual(warnings, [])

		# Same-scope clash with disabled item still blocks and mentions disabled.
		blocking, warnings = dialog._collectShortcutWarnings("kb:x", "")
		self.assertIn("Disabled Global", blocking)
		self.assertIn("disabled", blocking)

		# Cross-scope overlap with a DISABLED item must NOT emit a false priority warning.
		blocking, warnings = dialog._collectShortcutWarnings("kb:d", "")
		self.assertEqual(blocking, "")
		self.assertEqual(warnings, [])
		blocking, warnings = dialog._collectShortcutWarnings("kb:x", "notepad")
		self.assertEqual(blocking, "")
		self.assertEqual(warnings, [])

		# Active global overlap + live browseEnabled=True warning.
		blocking, warnings = dialog._collectShortcutWarnings("kb:g", "notepad")
		self.assertEqual(blocking, "")
		self.assertEqual(len(warnings), 1)
		self.assertIn("Global G", warnings[0])

		blocking, warnings = dialog._collectShortcutWarnings("kb:h", "")
		self.assertEqual(blocking, "")
		self.assertEqual(len(warnings), 1)
		self.assertIn("instant Access", warnings[0])

	def test_programs_registry_shortcuts_and_picker_dialog_background_load(self):
		import tempfile
		from pathlib import Path
		import auditcore.programs as programs
		from auditcore.program_picker_dialog import ProgramPickerDialog, formatProgramEntry

		# _readAppPathEntry tolerates non-string registry values without crashing.
		class FakeWinreg:
			def __init__(self, value):
				self.value = value

			def OpenKey(self, root, name):
				return self

			def __enter__(self):
				return self

			def __exit__(self, *a):
				return False

			def QueryValueEx(self, key, name):
				return (self.value, 4)

		self.assertIsNone(programs._readAppPathEntry(FakeWinreg(12345), None, "broken.exe"))
		self.assertIsNone(programs._readAppPathEntry(FakeWinreg(b"bytes"), None, "broken.exe"))

		# _readStartMenuShortcuts keeps "Helper" apps while skipping whole-word "Uninstall"/"Help".
		with tempfile.TemporaryDirectory() as td:
			root = Path(td) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
			root.mkdir(parents=True)
			for name in ("Voice Helper.lnk", "Uninstall App.lnk", "App Help.lnk", "Telegram.lnk"):
				(root / name).write_bytes(b"")
			with patch.dict(programs.os.environ, {"ProgramData": td, "APPDATA": ""}, clear=False):
				found = [e.name for e in programs._readStartMenuShortcuts()]
		self.assertEqual(sorted(found), ["Telegram", "Voice Helper"])

		# Store apps replace their own version-bound paths, and a running one is listed once.
		storeTarget = "shell:AppsFolder\\Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"
		versionedPath = "C:\\Program Files\\WindowsApps\\Microsoft.WindowsNotepad_11.2_x64\\Notepad.exe"
		appPath = programs.ProgramEntry("Notepad", "notepad", versionedPath, "installed")
		appsFolder = [("Notepad", "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"), ("Paint 3", "{GUID}\\paint.exe")]
		with (
			patch.object(programs.os, "name", "nt"),
			patch.object(programs, "_readAppPathsFromRegistry", return_value=[appPath]),
			patch.object(programs, "_readStartMenuShortcuts", return_value=[]),
			patch.object(programs, "_callWithComObject", return_value=appsFolder),
		):
			self.assertEqual([e.target for e in programs.listInstalledPrograms()], [storeTarget])
			# App restrictions need the process name, which only the registry entry has.
			self.assertEqual(programs.listInstalledPrograms(includeShortcuts=False), [appPath])
			running = programs.ProgramEntry("My notes", "notepad", storeTarget, "running")
			with patch.object(programs, "listRunningPrograms", return_value=[running]):
				self.assertEqual(programs.listAvailablePrograms(), [running])

		# The filter looks at names; a path is searched only for words that look like one.
		chrome = programs.ProgramEntry("Google Chrome", "chrome", r"C:\Program Files\Google\chrome.exe", "installed")
		for query, found in (("chr", True), ("go chr", True), ("program", False), ("google\\", True)):
			with self.subTest(query=query):
				self.assertEqual(programs.matchesProgramQuery(chrome, query), found)

		# formatProgramEntry avoids repeating identical running names.
		same = programs.ProgramEntry("notepad", "notepad", r"C:\Windows\notepad.exe", "running")
		diff = programs.ProgramEntry("Google Chrome", "chrome", r"C:\Chrome\chrome.exe", "running")
		self.assertEqual(formatProgramEntry(same), "notepad - running")
		self.assertEqual(formatProgramEntry(diff), "Google Chrome (chrome) - running")

		# ProgramPickerDialog loads asynchronously, enables controls, focuses filter, and handles empty matches.
		picker = ProgramPickerDialog.__new__(ProgramPickerDialog)
		picker._isDestroyed = False
		picker.allEntries = []
		picker.filteredEntries = []
		picker.selectedEntry = None
		picker.filterCtrl = Mock(GetValue=Mock(return_value=""))
		picker.listBox = Mock(GetSelection=Mock(return_value=0))
		picker.okButton = Mock()
		picker.EndModal = Mock()

		picker._onProgramsLoaded([same, diff])
		picker.filterCtrl.Enable.assert_called_with(True)
		picker.filterCtrl.SetFocus.assert_called_once()
		self.assertEqual(picker.filteredEntries, [same, diff])
		picker.okButton.Enable.assert_called_with(True)

		picker.filterCtrl.GetValue.return_value = "zzz"
		picker._updateList()
		self.assertEqual(picker.filteredEntries, [])
		picker.okButton.Enable.assert_called_with(False)
		picker.listBox.Set.assert_called_with(["No matching programs."])

		# Destroyed dialog ignores late background callback.
		picker._isDestroyed = True
		picker.filterCtrl.SetFocus.reset_mock()
		picker._onProgramsLoaded([same])
		picker.filterCtrl.SetFocus.assert_not_called()

	def test_item_dialog_loads_and_returns_keep_layer_open(self):
		dlg = dialogs.InstantAccessItemDialog.__new__(dialogs.InstantAccessItemDialog)
		dlg.existingItem = None
		dlg.configManager = Mock(getAllNames=Mock(return_value=set()), findGestureConflict=Mock(return_value=None))
		dlg.gesture = "a"
		dlg.actions = [{"type": "TextSnippets", "path": "hello", "textAction": "paste"}]
		dlg.nameCtrl = Mock(GetValue=Mock(return_value="Greeting"))
		dlg.appNameCtrl = Mock(GetValue=Mock(return_value=""))
		dlg.restrictToAppsCheck = Mock(GetValue=Mock(return_value=False))
		dlg.intervalCtrl = Mock(GetValue=Mock(return_value="0"))
		dlg.stopOnErrorCheck = Mock(GetValue=Mock(return_value=True))
		dlg.enabledCheck = Mock(GetValue=Mock(return_value=True))
		dlg.keepLayerOpenCheck = Mock(GetValue=Mock(return_value=True))
		dlg.announceChoice = Mock(GetSelection=Mock(return_value=0))

		result = dlg.validate()
		self.assertIsNotNone(result)
		self.assertTrue(result["keepLayerOpen"])

		dlg._loadExistingItem(
			{
				"name": "Greeting",
				"gestures": ["kb:a"],
				"actions": dlg.actions,
				"keepLayerOpen": True,
			}
		)
		dlg.keepLayerOpenCheck.SetValue.assert_called_with(True)
