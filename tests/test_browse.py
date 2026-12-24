import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from nvda_stubs import cm, io, normalizeGestureIdentifier, plugin, wx
import auditcore.browse as browse
import globalPluginHandler
import ui


def item(name, gesture, appName=""):
	return {"name": name, "gestures": [gesture], "appName": appName, "actions": []}


def storedItem(name, gesture, appName=""):
	data = {
		"name": name,
		"gesture": gesture,
		"actions": [{"type": "Websites", "data": {"url": "https://example.invalid"}}],
	}
	if appName:
		data["appName"] = appName
	return data


class BrowseHelperTests(unittest.TestCase):
	def test_usable_items_follow_current_app(self):
		globalG = item("Global G", "kb:g")
		notepadG = item("Notepad G", "kb:g", "notepad")
		wordOnly = item("Word only", "kb:w", "winword")
		items = [globalG, notepadG, wordOnly]
		self.assertEqual(browse.getUsableItems(items, "notepad"), [notepadG])
		self.assertEqual(browse.getUsableItems(items, "explorer"), [globalG])

	def test_sort_orders(self):
		items = [item("beta", "kb:a"), item("Alpha", "kb:shift+c"), item("gamma", "kb:b")]
		self.assertEqual([i["name"] for i in browse.sortItems(items, "list")], ["beta", "Alpha", "gamma"])
		self.assertEqual([i["name"] for i in browse.sortItems(items, "name")], ["Alpha", "beta", "gamma"])
		self.assertEqual([i["name"] for i in browse.sortItems(items, "key")], ["beta", "gamma", "Alpha"])

	def test_announcement_formats(self):
		gmail = item("Open Gmail", "kb:g")
		self.assertEqual(browse.formatItem(gmail, "nameKey"), "Open Gmail, g")
		self.assertEqual(browse.formatItem(gmail, "keyName"), "g, Open Gmail")
		self.assertEqual(browse.formatItem(gmail, "name"), "Open Gmail")


class BrowseSettingsTests(unittest.TestCase):
	def setUp(self):
		temp = tempfile.TemporaryDirectory()
		self.addCleanup(temp.cleanup)
		self.path = str(Path(temp.name) / "config.json")

	def write(self, settings):
		config = {"version": 3, "settings": settings, "items": [storedItem("a", "kb:a")]}
		Path(self.path).write_text(json.dumps(config), encoding="utf-8")

	def test_old_config_gets_disabled_defaults(self):
		self.write({"verbosity": "advanced"})
		settings = cm.ConfigManager(self.path).getSettings()
		self.assertEqual(settings["verbosity"], "advanced")
		self.assertIs(settings["browseEnabled"], False)
		self.assertEqual((settings["browseFormat"], settings["browseOrder"]), ("nameKey", "list"))

	def test_settings_roundtrip_in_one_save(self):
		self.write({})
		manager = cm.ConfigManager(self.path)
		manager.updateSettings(browseEnabled=True, browseFormat="keyName", browseOrder="key")
		settings = cm.ConfigManager(self.path).getSettings()
		self.assertEqual(
			(settings["browseEnabled"], settings["browseFormat"], settings["browseOrder"]),
			(True, "keyName", "key"),
		)

	def test_invalid_browse_settings_rejected(self):
		for settings in ({"browseFormat": "loud"}, {"browseOrder": 1}, {"browseEnabled": "yes"}):
			self.write(settings)
			with self.assertRaises(ValueError):
				io.loadConfigFromPathStrict(self.path)
		self.write({})
		with self.assertRaises(ValueError):
			cm.ConfigManager(self.path).updateSettings(browseFormat="loud")
		with self.assertRaises(ValueError):
			cm.ConfigManager(self.path).updateSettings(unknown=True)


class BrowseLayerTests(unittest.TestCase):
	def setUp(self):
		temp = tempfile.TemporaryDirectory()
		self.addCleanup(temp.cleanup)
		self.path = str(Path(temp.name) / "config.json")
		self.messages = []
		self.addCleanup(patch.stopall)
		patch.object(ui, "message", side_effect=self.messages.append).start()
		self.browseable = Mock()
		patch.object(ui, "browseableMessage", self.browseable, create=True).start()
		self.bound = {}
		self.app = "explorer"

	def makePlugin(self, items, enabled=True):
		config = {
			"version": 3,
			"settings": {"browseEnabled": enabled},
			"items": items,
		}
		Path(self.path).write_text(json.dumps(config), encoding="utf-8")
		instance = plugin.GlobalPlugin.__new__(plugin.GlobalPlugin)
		globalPluginHandler.GlobalPlugin.__init__(instance)
		instance._enabled = True
		instance.verbosityLevel = "beginner"
		instance.instantMode = False
		instance.gestureToItems = {}
		instance.loadedCommandCount = 0
		instance.layerItems = []
		instance.browseGestureScripts = {}
		instance._resetBrowseState()
		instance._keepLayerOpen = False
		instance.configManager = cm.ConfigManager(self.path)
		instance.executionQueue = Mock()
		instance.bindGestures = self.bound.update
		instance.clearGestureBindings = self.bound.clear
		instance.getCurrentAppName = lambda: self.app
		instance.queueTone = lambda *a: None
		instance._getGesturesForScript = lambda description, fallback: fallback
		instance.activateInstantMode(speak=False)
		return instance

	def test_foreground_remembers_the_last_app_that_is_not_nvda(self):
		instance = plugin.GlobalPlugin.__new__(plugin.GlobalPlugin)
		instance.previousAppName = ""
		nextHandler = Mock()
		for appModule in (
			types.SimpleNamespace(appName="Notepad"),
			types.SimpleNamespace(appName="nvda"),
			None,
		):
			instance.event_foreground(types.SimpleNamespace(appModule=appModule), nextHandler)
		self.assertEqual(instance.getPreviousAppName(), "notepad")
		self.assertEqual(nextHandler.call_count, 3)

	def test_an_item_can_name_several_apps(self):
		global_item = {"name": "global"}
		editors = {"name": "editors", "appName": "notepad, winword"}
		self.assertIs(browse.resolveItem([global_item, editors], "winword"), editors)
		self.assertIs(browse.resolveItem([global_item, editors], "excel"), global_item)
		self.assertIsNone(browse.resolveItem([editors], ""))

	def test_app_names_accept_both_commas_and_ignore_blanks(self):
		from auditcore.gestures import parseAppNames

		self.assertEqual(parseAppNames(" Notepad ,,\u060cWinword, notepad"), ["notepad", "winword"])
		self.assertEqual(parseAppNames(""), [])

	def test_captured_keys_become_keystroke_names(self):
		from auditcore.gestures import gestureToKeystroke

		self.assertEqual(gestureToKeystroke("control+shift+downArrow"), "control+shift+down")
		self.assertEqual(gestureToKeystroke("pagedown"), "page down")
		self.assertEqual(gestureToKeystroke("alt+f4"), "alt+f4")
		self.assertEqual(gestureToKeystroke("control+,"), "control+comma")
		self.assertEqual(gestureToKeystroke("control++"), "control+plus")
		self.assertEqual(gestureToKeystroke("+"), "plus")

	def test_item_choice_overrides_the_general_announce_setting(self):
		from auditcore.browse import shouldAnnounceName

		for general, choice, expected in (
			(True, "default", True),
			(False, "default", False),
			(False, "on", True),
			(True, "off", False),
		):
			with self.subTest(general=general, choice=choice):
				self.assertEqual(shouldAnnounceName({"announceName": choice}, general), expected)
		self.assertTrue(shouldAnnounceName({}, True))

	def test_disabled_items_leave_the_layer(self):
		action = {"type": "Websites", "data": {"url": "https://example.invalid"}}
		items = [
			{"name": "On", "gesture": "kb:y", "actions": [action]},
			{"name": "Off", "gesture": "kb:z", "enabled": False, "actions": [action]},
		]
		instance = self.makePlugin(items)
		self.assertNotIn("Off", [item["name"] for item in instance.layerItems])
		self.assertNotIn("kb:z", instance.gestureToItems)

	def press(self, instance, scriptName, gestureId="kb:x"):
		"""Run a bound script through getScript, as NVDA does, so layer closing is exercised."""
		identifiers = [gestureId]
		if gestureId.startswith("kb("):
			# NVDA sends a layout-free identifier after the layout-specific one.
			identifiers.append("kb:" + gestureId.split("):", 1)[1])
		gesture = types.SimpleNamespace(
			identifiers=identifiers,
			normalizedIdentifiers=[normalizeGestureIdentifier(i) for i in identifiers],
		)
		with patch.object(
			globalPluginHandler.GlobalPlugin,
			"getScript",
			lambda self, g: getattr(self, "script_" + scriptName),
		):
			instance.getScript(gesture)(gesture)

	def test_disabled_binds_no_browse_keys(self):
		instance = self.makePlugin([storedItem("a", "kb:a")], enabled=False)
		self.assertNotIn("kb:downarrow", self.bound)
		self.assertNotIn("kb:tab", self.bound)
		self.assertTrue(instance.instantMode)

	def test_item_keeps_its_key_and_other_browse_keys_still_bind(self):
		self.makePlugin([storedItem("Tab item", "kb:tab"), storedItem("Help item", "kb:h")])
		self.assertEqual(self.bound["kb:tab"], "runInstantItem")
		self.assertEqual(self.bound["kb:h"], "runInstantItem")
		self.assertEqual(self.bound["kb:downarrow"], "browseNext")
		self.assertEqual(self.bound["kb:f1"], "browseHelp")

	def test_browse_wraps_keeps_layer_open_and_enter_runs(self):
		instance = self.makePlugin([storedItem("One", "kb:1"), storedItem("Two", "kb:2")])
		self.press(instance, "browsePrevious")
		self.press(instance, "browseNext")
		self.press(instance, "browseNext")
		self.assertEqual(self.messages, ["Two, 2", "One, 1", "Two, 2"])
		self.assertTrue(instance.instantMode)
		self.press(instance, "browseActivate")
		instance.executionQueue.submit.assert_called_once()
		self.assertEqual(instance.executionQueue.submit.call_args.args[0]["name"], "Two")
		self.assertFalse(instance.instantMode)

	def test_enter_before_browsing_announces_and_keeps_layer_open(self):
		instance = self.makePlugin([storedItem("One", "kb:1")])
		self.press(instance, "browseActivate")
		instance.executionQueue.submit.assert_not_called()
		self.assertTrue(instance.instantMode)
		self.assertEqual(self.messages[-1], "No item selected.")

	def test_unassigned_and_other_app_keys_announce_and_keep_layer_open(self):
		instance = self.makePlugin([storedItem("Word only", "kb:w", "winword")])
		# Unassigned key
		self.press(instance, "invalidKey", "kb:q")
		self.assertTrue(instance.instantMode)
		self.assertEqual(self.messages[-1], "This gesture has no command assigned.")
		# Key bound only to another app (not a browse key)
		self.press(instance, "runInstantItem", "kb:w")
		self.assertTrue(instance.instantMode)
		self.assertEqual(self.messages[-1], "No item is available for this shortcut in this application.")
		instance.executionQueue.submit.assert_not_called()

	def test_unassigned_system_and_nvda_shortcuts_close_the_layer(self):
		cases = (("alt", False), ("windows", False), ("NVDA", False), ("shift", True), ("control", True))
		for modifier, staysOpen in cases:
			with self.subTest(modifier=modifier):
				instance = self.makePlugin([storedItem("One", "kb:1")])
				gesture = types.SimpleNamespace(
					identifiers=[f"kb:{modifier}+q"],
					normalizedIdentifiers=[f"kb:{modifier.lower()}+q"],
					modifierNames=[modifier],
				)
				with patch.object(globalPluginHandler.GlobalPlugin, "getScript", lambda self, g: None):
					instance.getScript(gesture)(gesture)
				self.assertEqual(instance.instantMode, staysOpen)

	def test_layer_closes_before_item_is_queued(self):
		instance = self.makePlugin([storedItem("One", "kb:1")])
		layerStatesDuringSubmit = []
		instance.executionQueue.submit.side_effect = lambda *a, **kw: layerStatesDuringSubmit.append(
			instance.instantMode
		)
		self.press(instance, "runInstantItem", "kb:1")
		self.assertEqual(layerStatesDuringSubmit, [False])

		instance.activateInstantMode(speak=False)
		self.press(instance, "browseNext")
		self.press(instance, "browseActivate")
		self.assertEqual(layerStatesDuringSubmit, [False, False])

	def test_physical_key_capture_and_layer_match_under_arabic_layout(self):
		import auditcore.gestures as gestures

		fakeWx = Mock(WXK_F1=300, WXK_F24=323, WXK_NUMPAD0=400, WXK_NUMPAD9=409, WXK_NONE=0)
		with patch.object(gestures, "wx", fakeWx):
			for rawVk, arabicChar, expected in ((0x41, "ش", "a"), (0xBA, "ك", ";"), (0xDB, "ج", "[")):
				event = Mock()
				event.GetKeyCode.return_value = 0
				event.GetRawKeyCode.return_value = rawVk
				event.GetUnicodeKey.return_value = ord(arabicChar)
				for mod in ("ControlDown", "AltDown", "ShiftDown", "MetaDown"):
					getattr(event, mod).return_value = False
				self.assertEqual(gestures.buildGestureNameFromEvent(event), expected)

		instance = self.makePlugin([storedItem("Semicolon", "kb:;")])
		arabicGesture = types.SimpleNamespace(
			identifiers=["kb:ك"],
			normalizedIdentifiers=["kb:ك"],
			vkCode=0xBA,
			isExtended=False,
			modifierNames=[],
		)
		with patch.object(globalPluginHandler.GlobalPlugin, "getScript", lambda self, g: None):
			script = instance.getScript(arabicGesture)
			script(arabicGesture)
		instance.executionQueue.submit.assert_called_once()
		self.assertEqual(instance.executionQueue.submit.call_args.args[0]["name"], "Semicolon")

	def test_latin_layouts_keep_their_own_punctuation_names(self):
		import auditcore.gestures as gestures

		# (virtual key, NVDA's name for it under the layout, name to store)
		cases = (
			(0xC0, "ö", "ö"), (0xBB, "plus", "plus"), (0xBF, "#", "#"),
			(0xDC, "ZIRKUMFLEX", "\\"), (0xC0, "ذ", "`"), (0xBE, "ز", "."), (0xBA, "", ";"),
		)
		for vkCode, layoutName, expected in cases:
			with self.subTest(layoutName=layoutName):
				with patch.object(gestures, "_layoutKeyName", return_value=layoutName):
					self.assertEqual(gestures.keyNameFromVirtualKey(vkCode), expected)
				pressed = types.SimpleNamespace(vkCode=vkCode, mainKeyName=layoutName, modifierNames=[])
				self.assertEqual(
					gestures.physicalGestureIdentifier(pressed), gestures.gestureKey("kb:" + expected)
				)

	def test_removed_addon_gestures_are_not_brought_back(self):
		import auditcore.gestures as gestures

		for scriptInfo, expected in (
			(types.SimpleNamespace(gestures=["kb:nvda+a"]), ["kb:nvda+a"]),
			(types.SimpleNamespace(gestures=[]), []),
			(None, ["kb:NVDA+e"]),
		):
			with self.subTest(expected=expected):
				mappings = {gestures.CATEGORY_LABEL: {"Toggle": scriptInfo}} if scriptInfo else {}
				with patch.object(gestures.inputCore.manager, "getAllGestureMappings", return_value=mappings):
					self.assertEqual(gestures.getAddonGestures("Toggle", ["kb:NVDA+e"]), expected)

	def test_user_gesture_entries_are_cleaned_up(self):
		import auditcore.gestures as gestures

		cls = plugin.GlobalPlugin
		new, old = f"{cls.__module__}.GlobalPlugin", "globalPlugins.instantAccess.GlobalPlugin"
		e, a = "kb:e+nvda", "kb:a+nvda"

		class GestureMap:
			"""The parts of NVDA's GlobalGestureMap that the add-on uses."""

			def __init__(self, sections):
				self.saves = 0
				self.entries = [
					(gesture, *location.rsplit(".", 1), None if script == "None" else script)
					for location, scripts in sections.items()
					for script, keys in scripts.items()
					for gesture in ([keys] if isinstance(keys, str) else keys)
				]

			def export(self):
				out = {}
				for gesture, module, className, script in self.entries:
					out.setdefault(f"{module}.{className}", {}).setdefault(str(script), []).append(gesture)
				return out

			def add(self, *entry):
				self.entries.append(entry)

			def remove(self, *entry):
				self.entries.remove(entry)

			def save(self):
				self.saves += 1

			def getScriptsForGesture(self, wanted):
				for gesture, _module, _className, script in self.entries:
					if gesture == wanted:
						yield cls, script

		toggle = "toggleInstantMode"
		cases = (
			# The tester's report: the old entry came first, so NVDA+E worked after its removal.
			({old: {toggle: e}, new: {toggle: a, "None": [e, e]}}, {new: {toggle: [a], "None": [e]}}),
			({old: {toggle: a, "None": e}}, {new: {toggle: [a], "None": [e]}}),
			# NVDA+E added again after a removal.
			({old: {"None": e}, new: {toggle: e}}, {}),
			({new: {toggle: e}}, {}),
			({new: {"None": e}, "other.GlobalPlugin": {"x": e}}, None),
			({}, None),
		)
		for before, after in cases:
			with self.subTest(before=before):
				gestureMap = GestureMap(before)
				with patch.object(gestures.inputCore.manager, "userGestureMap", gestureMap):
					changed = gestures.migrateUserGestures(cls, {toggle: ["kb:NVDA+e"]})
					self.assertEqual(changed, after is not None)
					self.assertEqual(gestureMap.saves, int(changed))
					if changed:
						self.assertEqual(gestureMap.export(), after)
					self.assertFalse(gestures.migrateUserGestures(cls, {toggle: ["kb:NVDA+e"]}))

		# NVDA blocks a removed gesture for the whole plugin; an item in the open layer still gets it.
		instance = self.makePlugin([{"name": "x", "gestures": ["kb:nvda+e"], "actions": [], "enabled": True}])
		instance.gestureToItems = {e: [{"name": "x"}]}
		gesture = types.SimpleNamespace(normalizedIdentifiers=[e], script=None)
		for removed, layerOpen, expected in ((True, True, True), (False, True, False), (True, False, False)):
			with self.subTest(removed=removed, layerOpen=layerOpen):
				gesture.script = None
				instance.instantMode = layerOpen
				gestureMap = GestureMap({new: {"None": e}} if removed else {})
				with patch.object(gestures.inputCore.manager, "userGestureMap", gestureMap):
					self.assertTrue(instance._decideExecuteGesture(gesture))
				self.assertEqual(gesture.script is not None, expected)

	def test_own_gestures_survive_the_layer_and_follow_input_gestures(self):
		import auditcore.gestures as gestures
		from auditcore.constants import REPORT_APP_NAME_DESCRIPTION, TOGGLE_DESCRIPTION

		descriptions = {"toggleInstantMode": TOGGLE_DESCRIPTION, "reportCurrentAppName": REPORT_APP_NAME_DESCRIPTION}
		defaults = {"kb:e+nvda": "toggleInstantMode", "kb:e+nvda+shift": "reportCurrentAppName"}
		instance = self.makePlugin([{"name": "x", "gestures": ["kb:g"], "actions": [], "enabled": True}])
		del instance._getGesturesForScript
		instance.bindGestures = lambda bound: self.bound.update(
			{normalizeGestureIdentifier(gesture): script for gesture, script in bound.items()}
		)
		userMap = {}

		def getAllGestureMappings():
			"""As in NVDA: user entries come first, then what is bound on the running plugin."""
			infos = {name: types.SimpleNamespace(gestures=[]) for name in descriptions}
			for source in (userMap, {g: s for g, s in self.bound.items() if g not in userMap}):
				for gesture, script in source.items():
					if script in infos:
						infos[script].gestures.append(gesture)
			return {gestures.CATEGORY_LABEL: {descriptions[name]: info for name, info in infos.items()}}

		with patch.object(gestures.inputCore.manager, "getAllGestureMappings", side_effect=getAllGestureMappings):
			for userEntries in ({}, {"kb:e+nvda": None, "kb:a+nvda": "toggleInstantMode"}):
				with self.subTest(userEntries=userEntries):
					userMap.clear()
					userMap.update(userEntries)
					instance.instantMode = True
					instance.deactivateInstantMode(speak=False)
					for _cycle in range(2):
						instance.activateInstantMode(speak=False)
						for gesture, script in userEntries.items():
							if script:
								self.assertEqual(self.bound.get(gesture), script)
						instance.deactivateInstantMode(speak=False)
						# NVDA itself applies the user's entries, so only the defaults are bound here.
						self.assertEqual(self.bound, defaults)
					expected = [g for g, s in userEntries.items() if s] or ["kb:e+nvda"]
					self.assertEqual(instance.getToggleGestures(), expected)

			with patch.object(instance.configManager, "getItems", return_value=[]):
				instance.activateInstantMode(speak=False)
			self.assertEqual(self.bound, defaults)

	def test_validate_gesture_name_is_layout_independent(self):
		import auditcore.gestures as gestures

		for valid in ("a", "control+shift+s", ";", "control+[", "control++", "+", "f12", "numLockNumpad1"):
			with self.subTest(valid=valid):
				self.assertTrue(gestures.validateGestureName(valid))
		for invalid in ("", "control", "control+", "control+control+a", "badmod+a", "a b"):
			with self.subTest(invalid=invalid):
				self.assertFalse(gestures.validateGestureName(invalid))

	def test_physical_key_matches_remapped_toggle_gesture_inside_layer(self):
		instance = self.makePlugin([storedItem("One", "kb:1")])
		instance._getGesturesForScript = (
			lambda desc, fallback: ["kb:;"] if "Toggle" in desc else fallback
		)
		instance.activateInstantMode(speak=False)
		arabicToggle = types.SimpleNamespace(
			identifiers=["kb:ك"],
			normalizedIdentifiers=["kb:ك"],
			vkCode=0xBA,
			isExtended=False,
			modifierNames=[],
		)
		with patch.object(globalPluginHandler.GlobalPlugin, "getScript", lambda self, g: None):
			instance.getScript(arabicToggle)(arabicToggle)
		self.assertFalse(instance.instantMode)

	def test_other_app_item_on_browse_key_falls_back_to_browsing(self):
		instance = self.makePlugin(
			[storedItem("Notepad tab", "kb:tab", "notepad"), storedItem("One", "kb:1")]
		)
		self.press(instance, "runInstantItem", "kb(desktop):tab")
		self.assertEqual(self.messages, ["One, 1"])
		self.assertTrue(instance.instantMode)
		instance.executionQueue.submit.assert_not_called()

	def test_help_opens_list_and_closes_layer(self):
		instance = self.makePlugin([storedItem("One", "kb:1"), storedItem("Word", "kb:w", "winword")])
		dialogMock = Mock()
		dialogMock.selectedItem = {"name": "One", "actions": []}
		queued = []
		with (
			patch("auditcore.plugin.HelpListDialog", return_value=dialogMock) as dialogCls,
			patch.object(plugin.wx, "CallAfter", side_effect=lambda fn, *a: queued.append((fn, a))),
			patch.object(plugin.gui, "message", create=True) as message,
		):
			message.displayDialogAsModal.return_value = wx.ID_OK
			self.press(instance, "browseHelp")
			# The dialog must open after the layer closes, or the layer catches what is typed in it.
			dialogCls.assert_not_called()
			self.assertFalse(instance.instantMode)
			fn, args = queued[0]
			fn(*args)
			dialogCls.assert_called_once()
			itemsArg = dialogCls.call_args.args[1]
			self.assertEqual([i["name"] for i in itemsArg], ["One"])
			instance.executionQueue.submit.assert_called_once()
			self.assertEqual(instance.executionQueue.submit.call_args.args[0]["name"], "One")
			self.assertEqual(
				instance.executionQueue.submit.call_args.kwargs.get("preDelay"),
				plugin.HELP_LIST_RUN_DELAY_SECONDS,
			)
			dialogMock.Destroy.assert_called_once()

	def test_shortcut_text_comes_from_the_identifier_not_the_layout(self):
		import auditcore.gestures as gestures
		import inputCore

		with patch.object(
			inputCore, "getDisplayTextForGestureIdentifier", return_value=("keyboard", "Ctrl+G"), create=True
		) as display:
			self.assertEqual(gestures.gestureDisplayText("kb:control+g"), "Ctrl+G")
		display.assert_called_once_with("kb:control+g")
		with patch.object(
			inputCore, "getDisplayTextForGestureIdentifier", side_effect=LookupError, create=True
		):
			self.assertEqual(gestures.gestureDisplayText("kb:control+g"), "control+g")

	def test_modifier_order_and_layout_do_not_matter(self):
		instance = self.makePlugin(
			[storedItem("Win item", "kb:windows+alt+x"), storedItem("Ctrl item", "kb:control+shift+y")]
		)
		for pressed, expected in (
			("kb:alt+windows+x", "Win item"),
			("kb(laptop):windows+alt+x", "Win item"),
			("kb(desktop):shift+control+y", "Ctrl item"),
		):
			with self.subTest(pressed=pressed):
				instance.executionQueue.submit.reset_mock()
				instance.activateInstantMode(speak=False)
				self.press(instance, "runInstantItem", pressed)
				self.assertEqual(instance.executionQueue.submit.call_args.args[0]["name"], expected)

	def test_no_usable_items_says_so(self):
		instance = self.makePlugin([storedItem("Word", "kb:w", "winword")])
		self.press(instance, "browseNext")
		self.assertEqual(self.messages, ["No items are available in this application."])
		self.assertTrue(instance.instantMode)

	def test_announced_count_excludes_other_app_items(self):
		instance = self.makePlugin([storedItem("One", "kb:1"), storedItem("Word", "kb:w", "winword")])
		instance.activateInstantMode(speak=True)
		self.assertEqual(self.messages[-1], "instant Access On. 1 commands loaded")

	def makeKeepOpenPlugin(self, action):
		item = storedItem("Keys", "kb:1")
		item["keepLayerOpen"] = True
		item["actions"] = [action]
		instance = self.makePlugin([item])
		future = Mock()
		instance.executionQueue.submit.return_value = future
		self.press(instance, "runInstantItem", "kb:1")
		return instance, future

	def finishItem(self, future):
		"""Run the callback of a finished item, and the calls it leaves for the main thread."""
		queued = []
		with (
			patch("auditcore.plugin.wx.CallAfter", lambda fn, *a: queued.append((fn, a))),
			patch("auditcore.plugin.wx.CallLater", lambda ms, fn, *a: fn(*a), create=True),
		):
			future.add_done_callback.call_args.args[0](future)
			for fn, args in queued:
				fn(*args)

	def test_open_layer_lets_the_keys_of_a_running_item_through(self):
		letter = types.SimpleNamespace(identifiers=["kb:1"], normalizedIdentifiers=["kb:1"], modifierNames=[])
		for action in (
			{"type": "Keystrokes", "data": {"keys": "1"}},
			{"type": "NvdaCommands", "data": {"commandId": "kb:1"}},
		):
			with self.subTest(action=action["type"]):
				instance, future = self.makeKeepOpenPlugin(action)
				self.assertTrue(instance.instantMode)
				self.assertNotIn("kb:1", self.bound)
				self.assertIn("toggleInstantMode", self.bound.values())
				with patch.object(globalPluginHandler.GlobalPlugin, "getScript", lambda self, g: None):
					self.assertIsNone(instance.getScript(letter))
				self.finishItem(future)
				self.assertEqual(self.bound["kb:1"], "runInstantItem")
				with patch.object(globalPluginHandler.GlobalPlugin, "getScript", lambda self, g: None):
					self.assertIsNotNone(instance.getScript(letter))

	def test_a_layer_closed_during_an_item_stays_closed(self):
		instance, future = self.makeKeepOpenPlugin({"type": "Keystrokes", "data": {"keys": "1"}})
		instance.deactivateInstantMode(speak=False)
		self.finishItem(future)
		self.assertFalse(instance.instantMode)
		self.assertNotIn("kb:1", self.bound)

	def test_typed_text_never_runs_an_item_in_an_open_layer(self):
		instance = self.makePlugin([storedItem("One", "kb:1")])
		packet = types.SimpleNamespace(
			identifiers=["kb:1"], normalizedIdentifiers=["kb:1"], modifierNames=[], vkCode=0xE7
		)
		with patch.object(globalPluginHandler.GlobalPlugin, "getScript", lambda self, g: Mock()):
			for busy in (True, False):
				instance.executionQueue.isBusy.return_value = busy
				self.assertEqual(instance.getScript(packet) is None, busy)

	def test_keep_layer_open_chains_items_and_passes_session_state(self):
		first = storedItem("Greeting", "kb:a")
		first["keepLayerOpen"] = True
		second = storedItem("Basmalah", "kb:s")
		instance = self.makePlugin([first, second])

		self.press(instance, "runInstantItem", "kb:a")
		self.assertTrue(instance.instantMode)
		firstSession = instance.executionQueue.submit.call_args.kwargs.get("chainState")
		self.assertIsNotNone(firstSession)

		# Follow-up item without keepLayerOpen closes the layer but keeps the same chain session.
		self.press(instance, "runInstantItem", "kb:s")
		self.assertFalse(instance.instantMode)
		secondSession = instance.executionQueue.submit.call_args.kwargs.get("chainState")
		self.assertIs(secondSession, firstSession)

		# Re-opening the layer starts a brand new chain session.
		instance.activateInstantMode(speak=False)
		self.press(instance, "runInstantItem", "kb:a")
		newSession = instance.executionQueue.submit.call_args.kwargs.get("chainState")
		self.assertIsNotNone(newSession)
		self.assertIsNot(newSession, firstSession)

		# Browse Enter activation also respects keepLayerOpen.
		self.press(instance, "browseNext")
		self.press(instance, "browseActivate")
		self.assertTrue(instance.instantMode)

	def test_toggle_closes_open_layer_immediately_even_when_busy_and_foreground_switch_closes_layer(self):
		first = storedItem("Greeting", "kb:a")
		first["keepLayerOpen"] = True
		instance = self.makePlugin([first])
		instance.executionQueue.isBusy.return_value = True

		# Pressing NVDA+E while layer is open closes the layer on the first press and cancels busy work.
		instance.script_toggleInstantMode(None)
		self.assertFalse(instance.instantMode)
		instance.executionQueue.cancelCurrent.assert_called_once()
		self.assertEqual(self.messages[-1], "instant Access Off")

		# Pressing NVDA+E when layer is closed and queue is busy announces Cancelled.
		instance.executionQueue.cancelCurrent.reset_mock()
		instance.script_toggleInstantMode(None)
		self.assertFalse(instance.instantMode)
		instance.executionQueue.cancelCurrent.assert_called_once()
		self.assertEqual(self.messages[-1], "Cancelled")

		# Foreground change to a different app auto-closes an open layer; same app keeps it open.
		instance.executionQueue.isBusy.return_value = False
		instance.getCurrentAppName = Mock(return_value="notepad")
		instance.activateInstantMode(speak=False)
		self.assertTrue(instance.instantMode)
		nextHandler = Mock()
		instance.event_foreground(types.SimpleNamespace(appModule=types.SimpleNamespace(appName="notepad")), nextHandler)
		self.assertTrue(instance.instantMode)
		instance.event_foreground(types.SimpleNamespace(appModule=types.SimpleNamespace(appName="chrome")), nextHandler)
		self.assertFalse(instance.instantMode)
		self.assertEqual(self.messages[-1], "instant Access Off")


if __name__ == "__main__":
	unittest.main()


class BrowseFilterTests(unittest.TestCase):
	def setUp(self):
		self.sampleItem = {
			"name": "Search Python",
			"gestures": ["kb:p"],
			"appName": "firefox, chrome",
			"actions": [
				{"type": "Websites", "path": "https://www.python.org", "arguments": ""},
				{"type": "Keystrokes", "path": "ctrl+f", "arguments": ""},
				{"type": "Programs", "path": "python.exe", "arguments": "--version"},
				{"type": "NvdaCommands", "path": "sayAll", "commandLabel": "Read all"},
				{"type": "TextSnippets", "path": "print('hello')", "textAction": "type"},
			],
		}

	def test_matching_by_individual_fields(self):
		# item name
		self.assertTrue(browse.matchesFilter(self.sampleItem, "search"))
		# shortcut
		self.assertTrue(browse.matchesFilter(self.sampleItem, "p"))
		# app name
		self.assertTrue(browse.matchesFilter(self.sampleItem, "firefox"))
		self.assertTrue(browse.matchesFilter(self.sampleItem, "chrome"))
		# action type and localized label
		self.assertTrue(browse.matchesFilter(self.sampleItem, "Websites"))
		self.assertTrue(browse.matchesFilter(self.sampleItem, "Keystrokes"))
		# URL/path
		self.assertTrue(browse.matchesFilter(self.sampleItem, "python.org"))
		self.assertTrue(browse.matchesFilter(self.sampleItem, "python.exe"))
		# arguments
		self.assertTrue(browse.matchesFilter(self.sampleItem, "--version"))
		# command label
		self.assertTrue(browse.matchesFilter(self.sampleItem, "Read all"))
		# snippet text
		self.assertTrue(browse.matchesFilter(self.sampleItem, "print('hello')"))

	def test_multi_word_query_across_different_fields(self):
		# name + action path
		self.assertTrue(browse.matchesFilter(self.sampleItem, "search python.org"))
		# app + shortcut
		self.assertTrue(browse.matchesFilter(self.sampleItem, "firefox p"))
		# action type + command label
		self.assertTrue(browse.matchesFilter(self.sampleItem, "NvdaCommands read"))

	def test_non_matching_query(self):
		self.assertFalse(browse.matchesFilter(self.sampleItem, "notepad"))
		self.assertFalse(browse.matchesFilter(self.sampleItem, "search notepad"))

	def test_the_default_snippet_action_does_not_match_other_items(self):
		website = {"name": "w", "actions": [{"type": "Websites", "path": "x", "textAction": "type"}]}
		self.assertFalse(browse.matchesFilter(website, "type"))

	def test_help_dialog_filter_and_selection(self):
		from auditcore.help_dialog import HelpListDialog

		dialog = HelpListDialog.__new__(HelpListDialog)
		dialog.allItems = [self.sampleItem]
		dialog.filteredItems = [self.sampleItem]
		dialog.browseFormat = "nameKey"
		dialog.selectedItem = None
		dialog.filterCtrl = Mock()
		dialog.listBox = Mock()
		dialog.runButton = Mock()
		dialog.EndModal = Mock()

		# Filter matches
		dialog.filterCtrl.GetValue.return_value = "python"
		dialog.onFilterChange(None)
		self.assertEqual(len(dialog.filteredItems), 1)
		dialog.listBox.Set.assert_called()
		dialog.listBox.SetSelection.assert_called_with(0)
		dialog.runButton.Enable.assert_called_with(True)

		# Filter does not match
		dialog.filterCtrl.GetValue.return_value = "unmatched"
		dialog.onFilterChange(None)
		self.assertEqual(len(dialog.filteredItems), 0)
		dialog.runButton.Enable.assert_called_with(False)

		# Run selected item
		dialog.filteredItems = [self.sampleItem]
		dialog.listBox.GetSelection.return_value = 0
		dialog.onRun(None)
		self.assertEqual(dialog.selectedItem, self.sampleItem)
		dialog.EndModal.assert_called_with(wx.ID_OK)
