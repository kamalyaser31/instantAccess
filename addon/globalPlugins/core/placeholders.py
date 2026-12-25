# -*- coding: utf-8 -*-
"""Placeholders and context variable resolution for instant Access."""

import addonHandler
from logHandler import log
import os
import re
import shutil
import subprocess
import time
import urllib.parse

from .constants import DEFAULT_TEXT_SNIPPET_ACTION
from .programs import readShortcutTarget

addonHandler.initTranslation()

ALLOWED_VARIABLES = {"date", "time", "clipboard", "selection", "file", "folder"}
CONTEXT_VARIABLES = {"selection", "file", "folder"}
CHAT_SHIFT_ENTER_APPS = frozenset(
	{
		"telegram",
		"whatsapp",
		"whatsapp.root",
		"discord",
		"slack",
		"teams",
		"ms-teams",
		"signal",
		"skype",
		"viber",
		"element",
		# In browsers Enter sends messages in web chats, and Shift+Enter adds a line in other fields.
		"chrome",
		"msedge",
		"firefox",
		"brave",
		"opera",
		"vivaldi",
		"thorium",
	}
)
# Code editors that look like web pages to NVDA. Shift+Enter can run the selected code in them.
PLAIN_ENTER_APPS = frozenset({"code", "code - insiders", "vscodium", "cursor", "windsurf"})
# IAccessible2 state that Chromium and Firefox set on one-line fields.
_IA2_STATE_SINGLE_LINE = 0x2000
# An inserted date stays attached to these, as in (12/16/26) and "12/16/26".
_NO_SPACE_AFTER_CHARS = frozenset("([{<\"'«“‘")
_NO_SPACE_BEFORE_CHARS = frozenset(".,;:!?)]}>\"'»”’،؛؟")
_LEADING_DATE_RE = re.compile(r"^\{date\}", re.IGNORECASE)
_TRAILING_DATE_RE = re.compile(r"\{date\}$", re.IGNORECASE)


def _maskEscapedBraces(text):
	return (text or "").replace("{{", "\x00").replace("}}", "\x01")


def extractVariables(text):
	"""Return set of variable names found in text, ignoring escaped braces."""
	if not text:
		return set()
	cleaned = text.replace("{{", "").replace("}}", "")
	return {
		match.group(1).lower()
		for match in re.finditer(r"\{([a-zA-Z]+)\}", cleaned)
		if match.group(1).lower() in ALLOWED_VARIABLES
	}


def _placeholderText(action):
	"""The one field of an action that can hold placeholders."""
	if action.get("type") in ("Websites", "TextSnippets"):
		return action.get("path", "")
	if action.get("type") == "Programs":
		return action.get("arguments", "")
	return ""


def actionNeedsContext(action):
	return bool(extractVariables(_placeholderText(action)) & CONTEXT_VARIABLES)


def _isInsertedSnippet(action):
	return (
		action.get("type") == "TextSnippets"
		and (action.get("textAction", DEFAULT_TEXT_SNIPPET_ACTION) or DEFAULT_TEXT_SNIPPET_ACTION)
		.strip()
		.lower()
		!= "copy"
	)


def actionNeedsCaretNeighbors(action):
	if not _isInsertedSnippet(action):
		return False
	masked = _maskEscapedBraces(action.get("path", ""))
	return bool(_LEADING_DATE_RE.search(masked) or _TRAILING_DATE_RE.search(masked))


def actionNeedsInputInfo(action):
	if not _isInsertedSnippet(action):
		return False
	raw = action.get("path", "") or ""
	return "\n" in raw or "\r" in raw or bool(extractVariables(raw) & {"clipboard", "selection"})


def itemNeedsContext(item):
	return any(
		actionNeedsContext(a) or actionNeedsCaretNeighbors(a) or actionNeedsInputInfo(a)
		for a in item.get("actions", [])
	)


def _registryPath():
	"""The PATH Windows stores, read fresh because add-ons can replace this process's PATH."""
	try:
		# Imported here because the tests also run on Linux, which has no winreg.
		import winreg
	except ImportError:
		return ""
	locations = (
		(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
		(winreg.HKEY_CURRENT_USER, "Environment"),
	)
	parts = []
	for root, subKey in locations:
		try:
			with winreg.OpenKey(root, subKey) as key:
				parts.append(os.path.expandvars(winreg.QueryValueEx(key, "Path")[0]))
		except OSError:
			continue
	return os.pathsep.join(parts)


def findOnPath(name):
	"""Locate a program by name, like shutil.which, even after another add-on replaced PATH."""
	return shutil.which(name) or shutil.which(name, path=_registryPath())


def _isBatchFile(path):
	"""Resolve the path as the executor does: a bare "npm" can be npm.cmd on the PATH."""
	cleaned = os.path.expandvars(os.path.expanduser((path or "").strip().strip("'\"")))
	resolved = cleaned if os.path.exists(cleaned) else (findOnPath(cleaned) or cleaned)
	if resolved.lower().endswith(".lnk"):
		# A shortcut to a batch file runs through cmd.exe too; one that cannot be read is not trusted.
		target = readShortcutTarget(resolved)
		if target is None:
			return True
		resolved = target
	return resolved.lower().endswith((".bat", ".cmd"))


def _quotePath(path):
	"""Quote one path; doubling a trailing backslash keeps it from escaping the closing quote."""
	return '"' + re.sub(r"(\\+)$", r"\1\1", path) + '"'


def _getEditableTextObject():
	import api

	focusObject = api.getFocusObject()
	if not focusObject:
		return None
	treeInterceptor = getattr(focusObject, "treeInterceptor", None)
	if (
		treeInterceptor
		and getattr(treeInterceptor, "isReady", False)
		and not getattr(treeInterceptor, "passThrough", True)
	):
		return treeInterceptor
	return focusObject


def getSelectionText():
	"""Read selected text from the focus object or tree interceptor on the main thread."""
	try:
		import textInfos

		target = _getEditableTextObject()
		if not target:
			return ""
		selectionInfo = target.makeTextInfo(textInfos.POSITION_SELECTION)
		return (getattr(selectionInfo, "text", "") or "").strip()
	except Exception as e:
		log.debugWarning("instantAccess: Could not read selection: %s", e)
		return ""


def getExplorerContext():
	"""Read selected files and current folder from File Explorer on the main thread."""
	try:
		import api

		focus = api.getFocusObject()
		appModule = getattr(focus, "appModule", None)
		appName = (getattr(appModule, "appName", "") or "").strip().lower()
		if appName != "explorer":
			return {"file": "", "folder": "", "fileList": []}
	except Exception:
		return {"file": "", "folder": "", "fileList": []}

	try:
		import comtypes.client
		import winUser

		foregroundHwnd = winUser.getForegroundWindow()
		# Without dynamic dispatch the generated wrapper has no Folder.Self, so the folder reads as empty.
		shell = comtypes.client.CreateObject("Shell.Application", dynamic=True)
		for window in shell.Windows():
			try:
				if getattr(window, "HWND", 0) == foregroundHwnd:
					doc = getattr(window, "Document", None)
					if not doc:
						continue
					folderPath = ""
					try:
						folderPath = str(doc.Folder.Self.Path or "")
					except Exception:
						pass
					selectedPaths = []
					try:
						selectedItems = doc.SelectedItems()
						count = getattr(selectedItems, "Count", 0)
						for i in range(count):
							item = selectedItems.Item(i)
							path = str(getattr(item, "Path", "") or "")
							if path:
								selectedPaths.append(path)
					except Exception:
						pass
					if selectedPaths:
						if len(selectedPaths) > 1:
							fileStr = subprocess.list2cmdline(selectedPaths)
						else:
							fileStr = selectedPaths[0]
					else:
						fileStr = ""
					return {
						"file": fileStr,
						"folder": folderPath,
						"fileList": selectedPaths,
					}
			except Exception:
				continue
	except Exception as e:
		log.debugWarning("instantAccess: Error querying File Explorer via COM: %s", e)

	return {"file": "", "folder": "", "fileList": []}


def _isBrowseModeActive(focusObject):
	treeInterceptor = getattr(focusObject, "treeInterceptor", None)
	return bool(
		treeInterceptor
		and getattr(treeInterceptor, "isReady", False)
		and not getattr(treeInterceptor, "passThrough", True)
	)


def getCaretNeighbors():
	"""Read the character before and after the active selection/caret on the main thread."""
	neighbors = {"charBefore": "", "charAfter": ""}
	try:
		import api
		import textInfos

		focusObject = api.getFocusObject()
		if not focusObject or _isBrowseModeActive(focusObject):
			return neighbors
		try:
			span = focusObject.makeTextInfo(textInfos.POSITION_SELECTION)
		except Exception:
			span = focusObject.makeTextInfo(textInfos.POSITION_CARET)
		unit = getattr(textInfos, "UNIT_CHARACTER", "character")
		before = span.copy()
		before.collapse()
		if before.move(unit, -1) == -1:
			before.expand(unit)
			neighbors["charBefore"] = (getattr(before, "text", "") or "")[:1]
		after = span.copy()
		after.collapse(end=True)
		after.expand(unit)
		neighbors["charAfter"] = (getattr(after, "text", "") or "")[:1]
	except Exception as e:
		log.debugWarning("instantAccess: Could not read caret neighbors: %s", e)
	return neighbors


def _isKnownSingleLine(focusObject):
	"""True only when the control itself says it has one line.

	NVDA never reports MULTILINE for UIA controls, so a missing state proves nothing there.
	"""
	from NVDAObjects.window.edit import EditBase

	if isinstance(focusObject, EditBase):
		# Windows edit controls carry this in their window style, which NVDA turns into the state.
		return True
	# A page can call its message box single-line (aria-multiline="false") although it takes
	# line breaks; on a page only an input element is sure to have one line.
	if _webTag(focusObject) not in ("", "input"):
		return False
	return bool((getattr(focusObject, "IA2States", 0) or 0) & _IA2_STATE_SINGLE_LINE)


def _webTag(focusObject):
	"""The HTML tag of a control on a web page, or "" outside one. Works in every browser and Electron app."""
	attributes = getattr(focusObject, "IA2Attributes", None)
	return (attributes.get("tag") or "").lower() if isinstance(attributes, dict) else ""


def getFocusInputInfo():
	"""Read whether the focused edit control is single-line and its appName on the main thread."""
	focusInfo = {"isSingleLine": False, "appName": "", "isWebPage": False}
	try:
		import api
		import controlTypes

		focusObject = api.getFocusObject()
		if not focusObject:
			return focusInfo
		focusInfo["appName"] = (
			getattr(getattr(focusObject, "appModule", None), "appName", "") or ""
		).strip().lower()
		focusInfo["isWebPage"] = bool(_webTag(focusObject))
		role = getattr(focusObject, "role", None)
		states = getattr(focusObject, "states", None) or set()
		roleEnum = controlTypes.Role
		stateEnum = controlTypes.State
		if role in (roleEnum.DOCUMENT, roleEnum.TERMINAL):
			return focusInfo
		isEditableInput = role in (roleEnum.EDITABLETEXT, roleEnum.PASSWORDEDIT) or (
			role == roleEnum.COMBOBOX and stateEnum.EDITABLE in states
		)
		focusInfo["isSingleLine"] = bool(
			isEditableInput and stateEnum.MULTILINE not in states and _isKnownSingleLine(focusObject)
		)
	except Exception as e:
		log.debugWarning("instantAccess: Could not read focus input info: %s", e)
	return focusInfo


def captureContextSnapshot(item=None):
	"""Capture main-thread context needed by *item* (or selection/Explorer when item is None)."""
	actions = item.get("actions", []) if item else None
	needSel = actions is None or any("selection" in extractVariables(_placeholderText(a)) for a in actions)
	needExp = actions is None or any(extractVariables(_placeholderText(a)) & {"file", "folder"} for a in actions)
	exp = getExplorerContext() if needExp else {"file": "", "folder": "", "fileList": []}
	snapshot = {
		"selection": getSelectionText() if needSel else "",
		"file": exp["file"],
		"folder": exp["folder"],
		"fileList": exp["fileList"],
	}
	if actions and any(actionNeedsCaretNeighbors(a) for a in actions):
		snapshot.update(getCaretNeighbors())
	if actions and any(actionNeedsInputInfo(a) for a in actions):
		snapshot.update(getFocusInputInfo())
	return snapshot


def applyDateBoundarySpacing(rawTemplate, resolvedText, context=None):
	"""Add a separating space when a {date} at the snippet boundary touches non-whitespace text."""
	if not (rawTemplate and resolvedText and context) or "date" not in extractVariables(rawTemplate):
		return resolvedText
	masked = _maskEscapedBraces(rawTemplate)
	before = context.get("charBefore", "") or ""
	after = context.get("charAfter", "") or ""
	separateBefore = before and not before.isspace() and before not in _NO_SPACE_AFTER_CHARS
	separateAfter = after and not after.isspace() and after not in _NO_SPACE_BEFORE_CHARS
	if _LEADING_DATE_RE.search(masked) and separateBefore and not resolvedText[0].isspace():
		resolvedText = " " + resolvedText
	if _TRAILING_DATE_RE.search(masked) and separateAfter and not resolvedText[-1].isspace():
		resolvedText += " "
	return resolvedText


def formatSnippetForTarget(text, context=None, textAction="paste"):
	"""Adapt line breaks to single-line inputs and chat apps. Returns (formattedText, newlineHotkey)."""
	text = text or ""
	if textAction == "copy":
		return text, "\n"
	context = context or {}
	normalized = text.replace("\r\n", "\n").replace("\r", "\n")
	if context.get("isSingleLine"):
		text = re.sub(r"[ \t]*\n+[ \t]*", " ", normalized)
	elif textAction == "type":
		# Each line break is sent as one key press; pasted text keeps its own line breaks.
		text = normalized
	appName = (context.get("appName", "") or "").strip().lower()
	isWebPage = bool(context.get("isWebPage"))
	if "\n" in normalized:
		log.debug(
			"instantAccess: line breaks (%s) in %r, single-line=%s, web page=%s",
			textAction, appName, bool(context.get("isSingleLine")), isWebPage,
		)
	# With an unknown app, Shift+Enter is the safe choice: a plain Enter could send a message.
	useShiftEnter = (
		textAction == "type"
		and appName not in PLAIN_ENTER_APPS
		and (not appName or isWebPage or appName in CHAT_SHIFT_ENTER_APPS)
	)
	return text, ("shift+enter" if useShiftEnter else "\n")


def validateItemContext(item, context=None):
	"""Check for safety and missing context variables before running any action in an item.

	Returns (True, None) if valid, or (False, error_message) if execution should stop.
	"""
	context = context or {}
	for action in item.get("actions", []):
		variables = extractVariables(_placeholderText(action))
		# cmd.exe would run & or | in the replaced text as commands.
		if (
			action.get("type") == "Programs"
			and variables & (CONTEXT_VARIABLES | {"clipboard"})
			and _isBatchFile(action.get("path", ""))
		):
			# Translators: Announced when variables are used in arguments of a batch file.
			return False, _("Error: Cannot use variables in batch file arguments.")
		if "selection" in variables and not context.get("selection"):
			# Translators: Announced when {selection} is used but nothing is selected.
			return False, _("No text is selected.")
		if "file" in variables and not context.get("file"):
			# Translators: Announced when {file} is used but no file is selected in File Explorer.
			return False, _("No file is selected in File Explorer.")
		if "folder" in variables and not context.get("folder"):
			# Translators: Announced when {folder} is used but no folder is open in File Explorer.
			return False, _("No folder is open in File Explorer.")
	return True, None


def resolveVariable(varName, context=None, getClipboardFn=None, encoding="raw"):
	"""Resolve a single variable value according to its encoding mode."""
	varName = varName.lower()
	if context is None:
		context = {}
	if varName == "date":
		val = time.strftime("%x")
	elif varName == "time":
		val = time.strftime("%X")
	elif varName == "clipboard":
		val = getClipboardFn() if getClipboardFn else ""
	elif varName == "selection":
		val = context.get("selection", "")
	elif varName == "file":
		val = context.get("file", "")
	elif varName == "folder":
		val = context.get("folder", "")
	else:
		return None

	val = str(val or "")
	if encoding == "url":
		return urllib.parse.quote(val)
	if encoding == "argument":
		if varName in ("file", "folder"):
			paths = (varName == "file" and context.get("fileList")) or [val]
			return " ".join(_quotePath(path) for path in paths)
		return subprocess.list2cmdline([val])
	return val


def substitutePlaceholders(text, context=None, getClipboardFn=None, encoding="raw"):
	"""Replace {date}, {time}, {clipboard}, {selection}, {file}, {folder}.

	Escaped braces {{ and }} are unescaped to { and }.
	"""
	if not text:
		return text

	escaped = text.replace("{{", "\x00").replace("}}", "\x01")

	def repl(match):
		varName = match.group(1).lower()
		resolved = resolveVariable(
			varName, context=context, getClipboardFn=getClipboardFn, encoding=encoding
		)
		if resolved is not None:
			return resolved
		return match.group(0)

	result = re.sub(r"\{([a-zA-Z]+)\}", repl, escaped)
	return result.replace("\x00", "{").replace("\x01", "}")
