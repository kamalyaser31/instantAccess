# -*- coding: utf-8 -*-

from logHandler import log
import os

import addonHandler
import api
import globalPluginHandler
import globalVars
import gui
import inputCore
import scriptHandler
import tones
import ui
import wx

from .browse import (
	formatItem,
	getUsableItems,
	resolveItem,
	shouldAnnounceName,
	sortItems,
)
from .help_dialog import HelpListDialog
from .config_manager import ConfigManager
from .constants import (
	ADDON_SCRIPT_GESTURES,
	BROWSE_GESTURES,
	CATEGORY_LABEL,
	DEFAULT_SETTINGS,
	REPORT_APP_NAME_DESCRIPTION,
	TOGGLE_DESCRIPTION,
	VERBOSITY_VALUES,
)
from .executor import ExecutionQueue, setClipboardText
from .gestures import (
	gestureKey,
	getAddonGestures,
	isRemovedByUser,
	migrateUserGestures,
	physicalGestureIdentifier,
)
from .settings_panel import InstantAccessSettingsPanel

addonHandler.initTranslation()



# Lets focus return to the target window before the chosen item types or presses keys.
HELP_LIST_RUN_DELAY_SECONDS = 0.3

# Time for the last keys of an item to pass before the layer takes keys again.
LAYER_RESUME_DELAY_MS = 50

# The key code Windows gives typed text; the character is in the scan code.
VK_PACKET = 0xE7

DEFAULT_SCRIPT_GESTURES = {
	"toggleInstantMode": ADDON_SCRIPT_GESTURES[TOGGLE_DESCRIPTION],
	"reportCurrentAppName": ADDON_SCRIPT_GESTURES[REPORT_APP_NAME_DESCRIPTION],
}


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	# Set while an item that presses keys runs with the layer kept open; a new object for each run.
	_layerSuspension = None
	_layerGestures = {}

	def __init__(self):
		super().__init__()
		self._enabled = False
		self.verbosityLevel = VERBOSITY_VALUES[0]
		self.instantMode = False
		self.gestureToItems = {}
		self.loadedCommandCount = 0
		self.layerItems = []
		self._layerBindings = {}
		self.browseSettings = dict(DEFAULT_SETTINGS)
		self.browseGestureScripts = {}
		self._resetBrowseState()
		self._keepLayerOpen = False
		self._chainState = None
		self._layerAppName = ""
		self.previousAppName = ""
		if globalVars.appArgs.secure:
			self.clearGestureBindings()
			return
		self._migrateUserGestures()
		self.executionQueue = ExecutionQueue()
		self._enabled = True
		configPath = os.path.join(globalVars.appArgs.configPath, "instantAccess", "config.json")
		self.configManager = ConfigManager(configPath)
		self.setVerbosityLevel(self.configManager.getVerbosityLevel())
		InstantAccessSettingsPanel.configManager = self.configManager
		InstantAccessSettingsPanel.onConfigChanged = self.onConfigChanged
		InstantAccessSettingsPanel.onRunItem = self.queueRunItemExecution
		InstantAccessSettingsPanel.getPreviousAppName = self.getPreviousAppName
		InstantAccessSettingsPanel.onVerbosityChanged = self.setVerbosityLevel
		InstantAccessSettingsPanel.executionQueue = self.executionQueue
		gui.settingsDialogs.NVDASettingsDialog.categoryClasses.append(InstantAccessSettingsPanel)
		inputCore.decide_executeGesture.register(self._decideExecuteGesture)

	def _migrateUserGestures(self):
		try:
			if migrateUserGestures(GlobalPlugin, DEFAULT_SCRIPT_GESTURES):
				log.info("instantAccess: Cleaned up the add-on's entries in the user gesture map")
		except Exception:
			log.exception("instantAccess: Could not clean up the user gesture map")

	def terminate(self):
		self._enabled = False
		if not hasattr(self, "executionQueue"):
			return
		inputCore.decide_executeGesture.unregister(self._decideExecuteGesture)
		self.executionQueue.shutdown()
		try:
			gui.settingsDialogs.NVDASettingsDialog.categoryClasses.remove(InstantAccessSettingsPanel)
		except ValueError:
			# Item not in list, which is fine
			pass
		except Exception as e:
			log.error("instantAccess: Error removing settings panel during termination: %s", e, exc_info=True)

		InstantAccessSettingsPanel.configManager = None
		InstantAccessSettingsPanel.onConfigChanged = None
		InstantAccessSettingsPanel.getPreviousAppName = None
		InstantAccessSettingsPanel.onRunItem = None
		InstantAccessSettingsPanel.onVerbosityChanged = None
		InstantAccessSettingsPanel.executionQueue = None
		self.deactivateInstantMode(speak=False)
		self.clearGestureBindings()
		super().terminate()

	def event_foreground(self, obj, nextHandler):
		# NVDA clears gui.mainFrame.prevFocus right after showing the settings dialog.
		appName = (getattr(obj.appModule, "appName", "") or "").strip().lower()
		if appName and appName != "nvda":
			self.previousAppName = appName
			layerApp = getattr(self, "_layerAppName", "")
			if getattr(self, "instantMode", False) and layerApp and appName != layerApp:
				# Switching to another window closes an open layer so it never traps typing silently.
				self.deactivateInstantMode(speak=True)
		nextHandler()

	def getPreviousAppName(self):
		return self.previousAppName

	def onConfigChanged(self):
		if self.instantMode:
			self.activateInstantMode(speak=False)

	def setVerbosityLevel(self, value):
		if value not in VERBOSITY_VALUES:
			value = VERBOSITY_VALUES[0]
		self.verbosityLevel = value

	def isAdvancedVerbosity(self):
		return self.verbosityLevel == VERBOSITY_VALUES[1]

	def queueTone(self, frequency, duration):
		wx.CallAfter(tones.beep, frequency, duration)

	def queueRunItemExecution(self, item, preDelay=0, chainState=None):
		if not item or not self._enabled:
			return
		announce = shouldAnnounceName(item, self.configManager.getSettings()["announceName"])
		return self.executionQueue.submit(item, preDelay=preDelay, announce=announce, chainState=chainState)

	def _gestureIdentifiers(self, gesture):
		identifiers = list(getattr(gesture, "normalizedIdentifiers", None) or ())
		physId = physicalGestureIdentifier(gesture)
		if physId and physId not in identifiers:
			identifiers.append(physId)
		return identifiers

	def _decideExecuteGesture(self, gesture):
		"""Let an open layer use a gesture that the user took away from the add-on's own commands."""
		if self.instantMode and not self._layerSuspension:
			identifiers = self._gestureIdentifiers(gesture)
			if any(key in self.gestureToItems for key in identifiers) and isRemovedByUser(self, identifiers):
				gesture.script = self.getScript(gesture)
		return True

	def getScript(self, gesture):
		if not self._enabled:
			return None
		if not self.instantMode or self._layerSuspension:
			return globalPluginHandler.GlobalPlugin.getScript(self, gesture)
		if getattr(gesture, "vkCode", None) == VK_PACKET and self.executionQueue.isBusy():
			# Text that a running item types must never run another item.
			return None
		script = globalPluginHandler.GlobalPlugin.getScript(self, gesture)
		if not script:
			physId = physicalGestureIdentifier(gesture)
			scriptName = self._layerBindings.get(physId) if physId else None
			if scriptName:
				script = getattr(self, "script_" + scriptName, None)
		if not script:
			script = self.script_invalidKey

		def wrappedScript(*args, **kwargs):
			# Browse scripts and unassigned-key notices set this so the layer stays open.
			self._keepLayerOpen = False
			try:
				return script(*args, **kwargs)
			finally:
				if not self._keepLayerOpen:
					self.finishInstantLayer()

		return wrappedScript

	def _getGesturesForScript(self, scriptDescription, fallback):
		return getAddonGestures(scriptDescription, fallback)

	def getToggleGestures(self):
		return self._getGesturesForScript(TOGGLE_DESCRIPTION, ADDON_SCRIPT_GESTURES[TOGGLE_DESCRIPTION])

	def getReportAppNameGestures(self):
		return self._getGesturesForScript(
			REPORT_APP_NAME_DESCRIPTION,
			ADDON_SCRIPT_GESTURES[REPORT_APP_NAME_DESCRIPTION],
		)

	def getCurrentAppName(self):
		try:
			focus = api.getFocusObject()
			appModule = getattr(focus, "appModule", None)
			appName = getattr(appModule, "appName", "")
			return (appName or "").strip().lower()
		except Exception as e:
			log.warning("instantAccess: Error getting current app name: %s", e)
			return ""

	def buildInstantGestures(self):
		items = [item for item in self.configManager.getItems() if item.get("enabled", True)]
		self.layerItems = items
		self.browseSettings = self.configManager.getSettings()
		self.gestureToItems = {}
		for item in items:
			for gesture in item.get("gestures", []):
				key = gestureKey(gesture)
				if key:
					self.gestureToItems.setdefault(key, []).append(item)
		self.loadedCommandCount = len(
			{item["name"] for itemsForGesture in self.gestureToItems.values() for item in itemsForGesture},
		)
		instantGestures = {}
		for gesture in self.gestureToItems.keys():
			instantGestures[gesture] = "runInstantItem"
		instantGestures.update(self.buildBrowseGestures())
		for gesture in self.getToggleGestures():
			instantGestures[gesture] = "toggleInstantMode"
		for gesture in self.getReportAppNameGestures():
			instantGestures[gesture] = "reportCurrentAppName"
		instantGestures["kb:escape"] = "exitInstantMode"
		return instantGestures

	def buildBrowseGestures(self):
		"""Bind browse keys that no item uses; items keep their keys and fall back to browsing."""
		self.browseGestureScripts = {}
		if not self.browseSettings.get("browseEnabled"):
			return {}
		for gesture, scriptName in BROWSE_GESTURES.items():
			self.browseGestureScripts[gestureKey(gesture)] = scriptName
		return {
			gesture: scriptName
			for gesture, scriptName in self.browseGestureScripts.items()
			if gesture not in self.gestureToItems
		}

	def _resetBrowseState(self):
		self.browseItems = None
		self.browseIndex = -1

	def activateInstantMode(self, speak=True):
		if not self._enabled:
			return
		self._resetBrowseState()
		instantGestures = self.buildInstantGestures()
		if self.loadedCommandCount <= 0:
			self.instantMode = False
			self._chainState = None
			self._layerAppName = ""
			self._bindOutsideLayer()
			if speak:
				# Translators: Announced when instant Access mode is turned on but no items exist.
				ui.message(_("No commands configured."))
			return
		self.instantMode = True
		self._chainState = {"hasInserted": False, "endedWithSpace": False}
		self._layerAppName = self.getCurrentAppName()
		self._layerBindings = {gestureKey(g): name for g, name in instantGestures.items() if gestureKey(g)}
		self._layerGestures = instantGestures
		self._layerSuspension = None
		self.clearGestureBindings()
		self.bindGestures(instantGestures)
		if speak:
			if self.isAdvancedVerbosity():
				# Translators: Short announcement when instant Access mode turns on (advanced verbosity).
				ui.message(_("On"))
			else:
				# Items restricted to other apps cannot run here, so they are not counted.
				count = len(getUsableItems(self.layerItems, self.getCurrentAppName()))
				# Translators: Announced when instant Access mode turns on. {count} is the number of usable items.
				ui.message(_("instant Access On. {count} commands loaded").format(count=count))

	def deactivateInstantMode(self, speak=True):
		if not self.instantMode:
			return
		self.instantMode = False
		self._chainState = None
		self._layerAppName = ""
		self._layerBindings = {}
		self._layerSuspension = None
		self._resetBrowseState()
		self._bindOutsideLayer()
		if speak:
			if self.isAdvancedVerbosity():
				# Translators: Short announcement when instant Access mode turns off (advanced verbosity).
				ui.message(_("Off"))
			else:
				# Translators: Announced when instant Access mode turns off.
				ui.message(_("instant Access Off"))

	def _bindOutsideLayer(self):
		# Only the defaults: NVDA itself applies the user's changes, and a copy of an added
		# gesture bound here would go on working after the user removes it.
		self.clearGestureBindings()
		self.bindGestures(
			{
				gesture: scriptName
				for scriptName, gestures in DEFAULT_SCRIPT_GESTURES.items()
				for gesture in gestures
			}
		)

	def _resumeLayer(self, suspension):
		# The layer may have closed, or opened again, while the item was running.
		if self._layerSuspension is not suspension:
			return
		self._layerSuspension = None
		self.clearGestureBindings()
		self.bindGestures(self._layerGestures)

	def finishInstantLayer(self):
		if self.instantMode:
			self.deactivateInstantMode(speak=False)

	def _rejectLayerKey(self, message, gesture):
		# Alt+Tab, Windows and NVDA shortcuts show the user has moved on; an open layer would swallow them all.
		modifiers = {name.lower() for name in getattr(gesture, "modifierNames", None) or ()}
		self._keepLayerOpen = not modifiers & {"alt", "windows", "nvda"}
		self.queueTone(250, 50)
		if not self.isAdvancedVerbosity():
			ui.message(message)

	def script_invalidKey(self, gesture):
		# Translators: Announced when a key with no item is pressed in instant Access mode.
		self._rejectLayerKey(_("This gesture has no command assigned."), gesture)

	def _announceUnavailableItem(self, gesture):
		# Translators: Announced when a shortcut belongs only to another application.
		self._rejectLayerKey(_("No item is available for this shortcut in this application."), gesture)

	@scriptHandler.script(
		category=CATEGORY_LABEL,
		description=TOGGLE_DESCRIPTION,
		gesture="kb:NVDA+e",
	)
	def script_toggleInstantMode(self, gesture):
		if not self._enabled:
			return
		if self.instantMode:
			if hasattr(self, "executionQueue") and self.executionQueue.isBusy():
				self.executionQueue.cancelCurrent()
			self.deactivateInstantMode()
			return
		if hasattr(self, "executionQueue") and self.executionQueue.isBusy():
			self.executionQueue.cancelCurrent()
			if self.isAdvancedVerbosity():
				self.queueTone(250, 50)
			else:
				# Translators: Announced when NVDA+E stops a running item.
				ui.message(_("Cancelled"))
			return
		self.activateInstantMode()

	def script_exitInstantMode(self, gesture):
		self.deactivateInstantMode()

	def _dispatchLayerItem(self, item):
		chainState = self._chainState
		suspension = None
		if item.get("keepLayerOpen"):
			self._keepLayerOpen = True
			if any(action.get("type") in ("Keystrokes", "NvdaCommands") for action in item.get("actions", [])):
				# NVDA handles the keys of these actions, so an open layer would catch them as its own.
				suspension = self._layerSuspension = object()
				self._bindOutsideLayer()
		else:
			# Tear down the layer before waking the worker so injected keys can never re-trigger layer bindings.
			self.finishInstantLayer()
		future = self.queueRunItemExecution(item, chainState=chainState)
		if suspension and future is None:
			self._resumeLayer(suspension)
		elif suspension:
			future.add_done_callback(
				lambda _future: wx.CallAfter(wx.CallLater, LAYER_RESUME_DELAY_MS, self._resumeLayer, suspension)
			)

	def script_runInstantItem(self, gesture):
		# NVDA's normalized identifiers, as used by ScriptableObject.getScript, keep modifier order stable.
		identifiers = self._gestureIdentifiers(gesture)
		candidateItems = []
		for gestureId in identifiers:
			candidateItems.extend(self.gestureToItems.get(gestureId, []))
		item = resolveItem(candidateItems, self.getCurrentAppName())
		if item is None:
			# The key belongs to an item for another app; let it browse here if it is a browse key.
			if not self._runBrowseFallback(identifiers, gesture):
				if candidateItems:
					self._announceUnavailableItem(gesture)
				else:
					self.script_invalidKey(gesture)
			return
		self._dispatchLayerItem(item)

	def _runBrowseFallback(self, identifiers, gesture):
		for gestureId in identifiers:
			scriptName = self.browseGestureScripts.get(gestureId)
			if scriptName:
				getattr(self, "script_" + scriptName)(gesture)
				return True
		return False

	def getBrowseItems(self):
		if self.browseItems is None:
			usable = getUsableItems(self.layerItems, self.getCurrentAppName())
			self.browseItems = sortItems(usable, self.browseSettings.get("browseOrder"))
		return self.browseItems

	def moveBrowse(self, step):
		self._keepLayerOpen = True
		items = self.getBrowseItems()
		if not items:
			# Translators: Announced when browsing the layer but no item can run in the current application.
			ui.message(_("No items are available in this application."))
			return
		if self.browseIndex < 0:
			self.browseIndex = 0 if step > 0 else len(items) - 1
		else:
			self.browseIndex = (self.browseIndex + step) % len(items)
		ui.message(formatItem(items[self.browseIndex], self.browseSettings.get("browseFormat")))

	def script_browseNext(self, gesture):
		self.moveBrowse(1)

	def script_browsePrevious(self, gesture):
		self.moveBrowse(-1)

	def script_browseActivate(self, gesture):
		if self.browseIndex < 0 or not self.browseItems:
			# Translators: Announced when Enter is pressed in browse mode before selecting an item.
			self._rejectLayerKey(_("No item selected."), gesture)
			return
		item = self.browseItems[self.browseIndex]
		self._dispatchLayerItem(item)

	def script_browseHelp(self, gesture):
		items = self.getBrowseItems()
		if not items:
			# Translators: Shown when no items can run in the current application.
			ui.message(_("No items are available in this application."))
			return
		# The layer closes when this script ends; opened from here, it would catch every key typed in the dialog.
		wx.CallAfter(self._showHelpList, items)

	def _showHelpList(self, items):
		dialog = HelpListDialog(gui.mainFrame, items, browseFormat=self.browseSettings.get("browseFormat"))
		result = gui.message.displayDialogAsModal(dialog)
		selectedItem = dialog.selectedItem
		dialog.Destroy()
		if result == wx.ID_OK and selectedItem:
			self.queueRunItemExecution(selectedItem, preDelay=HELP_LIST_RUN_DELAY_SECONDS)

	@scriptHandler.script(
		category=CATEGORY_LABEL,
		description=REPORT_APP_NAME_DESCRIPTION,
		gesture="kb:NVDA+shift+e",
	)
	def script_reportCurrentAppName(self, gesture):
		if not self._enabled:
			return
		appName = self.getCurrentAppName()
		if not appName:
			# Translators: Message announced when current application name could not be determined.
			ui.message(_("Could not determine current application name."))
			return
		if scriptHandler.getLastScriptRepeatCount() > 0:
			if setClipboardText(appName):
				# Translators: Message announced after the current app name was copied to the clipboard.
				ui.message(_("App name copied to clipboard."))
			return
		ui.message(appName)
