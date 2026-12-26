# -*- coding: utf-8 -*-

from logHandler import log

import inputCore
import re
import unicodedata
import wx

try:
	import vkCodes
except Exception:
	vkCodes = None

from .constants import CATEGORY_LABEL

# US QWERTY names for Windows OEM punctuation virtual keys (0xBA-0xDE). They replace the
# layout's own names only under non-Latin layouts, so these keys match under Arabic and English.
_OEM_VK_NAMES = {
	0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/",
	0xC0: "`", 0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
}
# The module of the plugin class up to version 2026.1, still found in the settings of old users.
_LEGACY_PLUGIN_MODULE = "globalPlugins.instantAccess"
_MODIFIER_VKS = frozenset({0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5})
_VALID_MODIFIER_NAMES = frozenset(
	{
		"control", "ctrl", "alt", "shift", "windows", "nvda",
		"leftcontrol", "rightcontrol", "leftalt", "rightalt",
		"leftshift", "rightshift", "leftwindows", "rightwindows",
	}
)
_KNOWN_SPECIAL_KEYS = frozenset(
	{
		"enter", "escape", "space", "tab", "backspace", "delete", "insert",
		"home", "end", "pageup", "pagedown", "leftarrow", "rightarrow", "uparrow", "downarrow",
		"numpadplus", "numpadminus", "numpadmultiply", "numpaddivide", "numpaddecimal",
		"numpadenter", "numpadinsert", "numpaddelete", "plus", "applications", "printscreen",
		"pause", "capslock", "numlock", "scrolllock",
	}
	| {f"f{n}" for n in range(1, 25)}
	| {f"numpad{d}" for d in range(10)}
	| {f"numlocknumpad{d}" for d in range(10)}
)


# Captured key names that the keyboard library spells differently.
_KEYSTROKE_NAMES = {
	"leftarrow": "left",
	"rightarrow": "right",
	"uparrow": "up",
	"downarrow": "down",
	"pageup": "page up",
	"pagedown": "page down",
	"numpad1": "numpadend",
	"numpad2": "numpaddown",
	"numpad3": "numpadpagedown",
	"numpad4": "numpadleft",
	"numpad5": "numpadclear",
	"numpad6": "numpadright",
	"numpad7": "numpadhome",
	"numpad8": "numpadup",
	"numpad9": "numpadpageup",
	",": "comma",
}
_KEYSTROKE_NAMES.update((f"numlocknumpad{digit}", f"numpad{digit}") for digit in range(10))


def parseAppNames(value):
	"""The app names in a stored or typed list, lower case, without repeats, in their order.

	The Arabic comma counts too, because an Arabic keyboard layout types it.
	"""
	names = (name.strip().lower() for name in re.split("[,\u060c]", value or ""))
	return list(dict.fromkeys(name for name in names if name))


def appNamesConflict(first, second):
	"""Two items with one shortcut clash when both are global or when they share an app."""
	firstNames, secondNames = set(parseAppNames(first)), set(parseAppNames(second))
	return bool(firstNames & secondNames) or not (firstNames or secondNames)


def gestureToKeystroke(gestureName):
	"""Turn a captured shortcut into the text the Keystrokes action sends."""
	parts = [part for part in gestureName.split("+") if part]
	if gestureName.endswith("+"):
		parts.append("plus")
	return "+".join(_KEYSTROKE_NAMES.get(part.lower(), part.lower()) for part in parts)


def formatGestureForDisplay(gesture):
	if not gesture:
		return ""
	gesture = gesture.strip()
	if gesture.lower().startswith("kb:"):
		return gesture[3:]
	return gesture


def gestureDisplayText(gesture):
	"""The shortcut as NVDA's Input Gestures dialog shows it (localized key names).

	Built from the identifier alone. KeyboardInputGesture.fromName would ask the active keyboard
	layout for letters, which gives a wrong label under layouts without Latin letters, such as Arabic.
	"""
	name = formatGestureForDisplay(gesture)
	if not name:
		return ""
	try:
		label = inputCore.getDisplayTextForGestureIdentifier(gestureKey(gesture))[1]
	except Exception:
		label = None
	return label if isinstance(label, str) and label else name


def normalizeGesture(gesture):
	if not gesture:
		return ""
	gesture = gesture.strip()
	if gesture.lower().startswith("kb:"):
		gesture = gesture[3:]
	gesture = gesture.strip()
	if not gesture:
		return ""
	return "kb:" + gesture.lower()


def gestureKey(gesture):
	"""Match NVDA's own lookup: lower case with sorted modifiers, so modifier order never matters.

	NVDA sends a layout-free kb: identifier with every key press, so one key covers all layouts.
	"""
	gesture = (gesture or "").strip()
	if not gesture:
		return ""
	return inputCore.normalizeGestureIdentifier(gesture)


def getAddonGestures(scriptDescription, fallback):
	"""Gestures bound to one of this add-on's scripts, read at call time so Input Gestures changes apply."""
	try:
		categoryMap = inputCore.manager.getAllGestureMappings().get(CATEGORY_LABEL, {})
		scriptInfo = categoryMap.get(scriptDescription)
		if scriptInfo is not None:
			# An empty list means the user removed every gesture in Input Gestures.
			return list(getattr(scriptInfo, "gestures", None) or ())
	except Exception as e:
		log.warning("instantAccess: Error retrieving gestures for '%s': %s", scriptDescription, e)
	return list(fallback)


def migrateUserGestures(pluginClass, defaults):
	"""Keep one entry per gesture for *pluginClass* in the user's Input Gestures settings.

	Up to version 2026.1 the class lived in globalPlugins.instantAccess. NVDA stores a gesture with
	the module of its class and obeys the first entry, so an entry kept under the old module went on
	working after the user removed the gesture. An entry that only repeats a default is dropped too:
	NVDA would remove that entry alone, and the default would stay. *defaults* maps script names to
	their default gestures.
	"""
	gestureMap = inputCore.manager.userGestureMap
	current = (pluginClass.__module__, pluginClass.__name__)
	stored = []
	exported = gestureMap.export()
	for module, className in (current, (_LEGACY_PLUGIN_MODULE, pluginClass.__name__)):
		section = exported.get(f"{module}.{className}", {})
		entries = [
			(gesture, module, className, None if scriptName == "None" else scriptName)
			for scriptName, gestures in section.items()
			for gesture in ([gestures] if isinstance(gestures, str) else gestures)
		]
		# NVDA deletes a script entry when the gesture is removed, so one that is left is newer than a removal.
		stored.extend(sorted(entries, key=lambda entry: entry[3] is None))
	wanted = {}
	for gesture, _module, _className, scriptName in stored:
		wanted.setdefault(gesture, scriptName)
	for scriptName, gestures in defaults.items():
		for gesture in map(gestureKey, gestures):
			if wanted.get(gesture) == scriptName:
				del wanted[gesture]
	if sorted(stored, key=str) == sorted(((g, *current, s) for g, s in wanted.items()), key=str):
		return False
	for entry in stored:
		gestureMap.remove(*entry)
	for gesture, scriptName in wanted.items():
		gestureMap.add(gesture, *current, scriptName)
	gestureMap.save()
	return True


def isRemovedByUser(plugin, identifiers):
	"""Return True when the user removed the gesture from *plugin* in Input Gestures.

	NVDA then blocks the gesture for every script of the plugin, items included.
	"""
	for identifier in identifiers:
		for pluginClass, scriptName in inputCore.manager.userGestureMap.getScriptsForGesture(identifier):
			if isinstance(plugin, pluginClass):
				return scriptName is None
	return False


def validateGestureName(gestureName):
	"""Validate a gesture name independently of the active Windows keyboard layout."""
	raw = (gestureName or "").strip()
	if not raw:
		return False
	if raw == "+":
		parts = ["plus"]
	elif raw.endswith("++"):
		parts = raw[:-2].split("+") + ["plus"]
	else:
		parts = raw.split("+")
	parts = [part.lower() for part in parts]
	if not parts or any(not part or any(ch.isspace() for ch in part) for part in parts):
		return False
	modifiers, mainKey = parts[:-1], parts[-1]
	if any(mod not in _VALID_MODIFIER_NAMES for mod in modifiers) or len(set(modifiers)) != len(modifiers):
		return False
	if mainKey in _VALID_MODIFIER_NAMES:
		return False
	if len(mainKey) == 1:
		return mainKey.isprintable() and not mainKey.isspace()
	byName = getattr(vkCodes, "byName", None) or {}
	return mainKey in _KNOWN_SPECIAL_KEYS or mainKey in byName


def _layoutKeyName(vkCode):
	"""The name NVDA gives a punctuation key under the active keyboard layout."""
	try:
		import keyboardHandler

		return keyboardHandler.KeyboardInputGesture((), vkCode, 0, False).mainKeyName
	except Exception as e:
		log.debugWarning("instantAccess: Could not read the layout name of a key: %s", e)
		return ""


def _isUsableLayoutName(name):
	"""False for letters of non-Latin scripts and for dead keys, which NVDA names by description."""
	if name == "plus":
		return True
	if not isinstance(name, str) or len(name) != 1 or not name.isprintable() or name.isspace():
		return False
	isLetter = unicodedata.category(name)[0] in "LM"
	return not isLetter or unicodedata.name(name, "").startswith("LATIN")


def keyNameFromVirtualKey(vkCode, isExtended=False, layoutName=None):
	"""Map a virtual key to an NVDA key name that is the same under Arabic and English layouts.

	*layoutName* is NVDA's own name for the key, when the caller already has it.
	"""
	if not isinstance(vkCode, int) or vkCode <= 0 or vkCode in _MODIFIER_VKS:
		return ""
	if 0x30 <= vkCode <= 0x39 or 0x41 <= vkCode <= 0x5A:
		return chr(vkCode).lower()
	if vkCode in _OEM_VK_NAMES:
		name = _layoutKeyName(vkCode) if layoutName is None else layoutName
		return name.lower() if _isUsableLayoutName(name) else _OEM_VK_NAMES[vkCode]
	byCode = getattr(vkCodes, "byCode", None)
	if byCode:
		name = byCode.get((vkCode, bool(isExtended)))
		if not name:
			name = byCode.get((vkCode, None))
		if name:
			return name
	return ""


def gestureNameFromNvda(gesture):
	"""Name the keys of an NVDA keyboard gesture, such as "NVDA+e", or return "" for an unknown key."""
	vkCode = getattr(gesture, "vkCode", None)
	if not isinstance(vkCode, int):
		return ""
	mainKey = keyNameFromVirtualKey(
		vkCode, getattr(gesture, "isExtended", False), layoutName=getattr(gesture, "mainKeyName", "")
	)
	if not mainKey:
		return ""
	return "+".join([*(getattr(gesture, "modifierNames", None) or ()), mainKey])


def physicalGestureIdentifier(gesture):
	"""Return the kb: identifier that capture stores for this key, if its virtual key is available."""
	name = gestureNameFromNvda(gesture)
	return gestureKey("kb:" + name) if name else ""


def isModifierPress(gesture):
	"""Return True for a modifier key, also when NVDA lets a second press of its own key through."""
	import keyboardHandler

	return bool(
		gesture.isModifier
		or keyboardHandler.isNVDAModifierKey(gesture.vkCode, getattr(gesture, "isExtended", False))
	)


def getKeyNameFromEvent(event):
	keyCode = event.GetKeyCode()
	if keyCode in (wx.WXK_SHIFT, wx.WXK_CONTROL, wx.WXK_ALT, wx.WXK_WINDOWS_LEFT, wx.WXK_WINDOWS_RIGHT):
		return ""
	if wx.WXK_F1 <= keyCode <= wx.WXK_F24:
		return f"f{keyCode - wx.WXK_F1 + 1}"
	if wx.WXK_NUMPAD0 <= keyCode <= wx.WXK_NUMPAD9:
		return f"numLockNumpad{keyCode - wx.WXK_NUMPAD0}"
	keyMap = {
		wx.WXK_RETURN: "enter",
		wx.WXK_ESCAPE: "escape",
		wx.WXK_SPACE: "space",
		wx.WXK_TAB: "tab",
		wx.WXK_BACK: "backspace",
		wx.WXK_DELETE: "delete",
		wx.WXK_INSERT: "insert",
		wx.WXK_HOME: "home",
		wx.WXK_END: "end",
		wx.WXK_PAGEUP: "pageup",
		wx.WXK_PAGEDOWN: "pagedown",
		wx.WXK_LEFT: "leftArrow",
		wx.WXK_RIGHT: "rightArrow",
		wx.WXK_UP: "upArrow",
		wx.WXK_DOWN: "downArrow",
		wx.WXK_ADD: "numpadPlus",
		wx.WXK_SUBTRACT: "numpadMinus",
		wx.WXK_MULTIPLY: "numpadMultiply",
		wx.WXK_DIVIDE: "numpadDivide",
		wx.WXK_NUMPAD_ADD: "numpadPlus",
		wx.WXK_NUMPAD_SUBTRACT: "numpadMinus",
		wx.WXK_NUMPAD_MULTIPLY: "numpadMultiply",
		wx.WXK_NUMPAD_DIVIDE: "numpadDivide",
		wx.WXK_NUMPAD_DECIMAL: "numpadDecimal",
		wx.WXK_NUMPAD_ENTER: "numpadEnter",
		wx.WXK_NUMPAD_HOME: "numpad7",
		wx.WXK_NUMPAD_END: "numpad1",
		wx.WXK_NUMPAD_UP: "numpad8",
		wx.WXK_NUMPAD_DOWN: "numpad2",
		wx.WXK_NUMPAD_LEFT: "numpad4",
		wx.WXK_NUMPAD_RIGHT: "numpad6",
		wx.WXK_NUMPAD_PAGEUP: "numpad9",
		wx.WXK_NUMPAD_PAGEDOWN: "numpad3",
		wx.WXK_NUMPAD_INSERT: "numpadInsert",
		wx.WXK_NUMPAD_DELETE: "numpadDelete",
		wx.WXK_NUMPAD_BEGIN: "numpad5",
	}
	if keyCode in keyMap:
		return keyMap[keyCode]
	# Prefer the physical Windows virtual key over GetUnicodeKey so Arabic and English layouts
	# map the same physical key to the same NVDA shortcut name.
	rawKeyCode = event.GetRawKeyCode() if hasattr(event, "GetRawKeyCode") else 0
	if isinstance(rawKeyCode, int) and (
		0x30 <= rawKeyCode <= 0x39 or 0x41 <= rawKeyCode <= 0x5A or rawKeyCode in _OEM_VK_NAMES
	):
		return keyNameFromVirtualKey(rawKeyCode)
	if 32 <= keyCode <= 126:
		return chr(keyCode).lower()
	unicodeKey = event.GetUnicodeKey()
	if unicodeKey != wx.WXK_NONE and unicodeKey >= 32:
		char = chr(unicodeKey)
		return char.lower()
	return ""


def buildGestureNameFromEvent(event):
	keyName = getKeyNameFromEvent(event)
	if not keyName:
		return ""
	modifiers = []
	if event.ControlDown():
		modifiers.append("control")
	if event.AltDown():
		modifiers.append("alt")
	if event.ShiftDown():
		modifiers.append("shift")
	if event.MetaDown():
		modifiers.append("windows")
	return "+".join(modifiers + [keyName])
