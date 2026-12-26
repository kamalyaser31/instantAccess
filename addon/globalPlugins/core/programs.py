# -*- coding: utf-8 -*-
"""Discover running and installed Windows programs for the program and app pickers."""

import ctypes
from dataclasses import dataclass
from logHandler import log
import os
from pathlib import Path
import re

_SKIP_SHORTCUT_RE = re.compile(
	r"\b(uninstall|remove|readme|help|manual|website|documentation|deinstallieren)\b|إلغاء التثبيت",
	re.IGNORECASE,
)
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_MAX_PATH_CHARS = 1024
_HOST_FRAME_APP = "applicationframehost"
_UWP_CORE_WINDOW_CLASS = "Windows.UI.Core.CoreWindow"
_STORE_TARGET_PREFIX = "shell:AppsFolder\\"


@dataclass(frozen=True)
class ProgramEntry:
	name: str
	appName: str
	target: str
	source: str


def _callWithComObject(progId, func):
	"""Return func(COM object), or None on failure, on a thread that may not have used COM yet.

	*func* must return plain values: every COM object has to be released before COM is closed.
	"""
	try:
		import comtypes
		import comtypes.client
	except ImportError:
		return None
	comtypes.CoInitialize()
	try:
		try:
			return func(comtypes.client.CreateObject(progId, dynamic=True))
		except Exception as e:
			log.debugWarning("instantAccess: %s failed: %s", progId, e)
			return None
	finally:
		comtypes.CoUninitialize()


def readShortcutTarget(path):
	"""Return the path a .lnk file points to, or None when it cannot be read."""
	return _callWithComObject("WScript.Shell", lambda shell: str(shell.CreateShortcut(path).TargetPath or ""))


def _isStorePackagePath(path):
	"""Store apps live in a folder named after their version, so their path breaks on every update."""
	return "\\windowsapps\\" in path.lower()


def _createWin32Apis():
	user32 = ctypes.WinDLL("user32", use_last_error=True)
	kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
	kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
	kernel32.OpenProcess.restype = ctypes.c_void_p
	kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
	kernel32.CloseHandle.restype = ctypes.c_int
	kernel32.QueryFullProcessImageNameW.argtypes = [
		ctypes.c_void_p,
		ctypes.c_uint32,
		ctypes.c_wchar_p,
		ctypes.POINTER(ctypes.c_uint32),
	]
	kernel32.QueryFullProcessImageNameW.restype = ctypes.c_int
	kernel32.GetApplicationUserModelId.argtypes = [
		ctypes.c_void_p,
		ctypes.POINTER(ctypes.c_uint32),
		ctypes.c_wchar_p,
	]
	kernel32.GetApplicationUserModelId.restype = ctypes.c_long
	user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
	user32.IsWindowVisible.restype = ctypes.c_int
	user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
	user32.GetWindowTextLengthW.restype = ctypes.c_int
	user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
	user32.GetWindowTextW.restype = ctypes.c_int
	user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
	user32.GetClassNameW.restype = ctypes.c_int
	user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
	user32.GetWindowThreadProcessId.restype = ctypes.c_uint32
	return user32, kernel32


def _storeTargetForPid(kernel32, pid):
	"""Return the launch target of a Store app, which stays valid across updates, or an empty string."""
	handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, 0, pid)
	if not handle:
		return ""
	try:
		buffer = ctypes.create_unicode_buffer(_MAX_PATH_CHARS)
		length = ctypes.c_uint32(len(buffer))
		if kernel32.GetApplicationUserModelId(handle, ctypes.byref(length), buffer) == 0 and "!" in buffer.value:
			return _STORE_TARGET_PREFIX + buffer.value
		return ""
	finally:
		kernel32.CloseHandle(handle)


def _executablePathForPid(kernel32, pid):
	handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, 0, pid)
	if not handle:
		return ""
	try:
		buffer = ctypes.create_unicode_buffer(_MAX_PATH_CHARS)
		length = ctypes.c_uint32(len(buffer))
		if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
			return buffer.value
		return ""
	finally:
		kernel32.CloseHandle(handle)


def _resolveNvdaAppName(pid, exePath):
	"""Ask NVDA's appModuleHandler for the appName (handles hosted apps), falling back to exe stem."""
	try:
		import appModuleHandler

		nvdaName = appModuleHandler.getAppNameFromProcessID(pid, includeExt=False)
		if isinstance(nvdaName, str) and nvdaName.strip():
			return nvdaName.strip().lower()
	except Exception:
		pass
	return Path(exePath).stem.lower() if exePath else ""


def _resolveUwpChildPid(user32, parentHwnd, hostPid):
	"""Find the real UWP CoreWindow child PID hosted inside ApplicationFrameHost."""
	EnumChildProc = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
	user32.EnumChildWindows.argtypes = [ctypes.c_void_p, EnumChildProc, ctypes.c_void_p]
	user32.EnumChildWindows.restype = ctypes.c_int
	foundPid = [0]

	def onChild(childHwnd, _lparam):
		try:
			classBuf = ctypes.create_unicode_buffer(128)
			if user32.GetClassNameW(childHwnd, classBuf, len(classBuf)):
				if classBuf.value == _UWP_CORE_WINDOW_CLASS:
					childPid = ctypes.c_uint32(0)
					user32.GetWindowThreadProcessId(childHwnd, ctypes.byref(childPid))
					if childPid.value and childPid.value != hostPid:
						foundPid[0] = childPid.value
						return 0
		except Exception:
			pass
		return 1

	user32.EnumChildWindows(parentHwnd, EnumChildProc(onChild), 0)
	return foundPid[0]


def _friendlyWindowName(user32, hwnd, fallbackStem):
	length = user32.GetWindowTextLengthW(hwnd)
	if length <= 0:
		return fallbackStem
	buf = ctypes.create_unicode_buffer(min(length + 1, 256))
	user32.GetWindowTextW(hwnd, buf, len(buf))
	title = buf.value.strip()
	if not title:
		return fallbackStem
	# Keep the trailing app segment from titles like "Document.txt - Notepad" when concise.
	tail = title.rsplit(" - ", 1)[-1].strip()
	return tail if 1 <= len(tail) <= 40 else fallbackStem


def listRunningPrograms(requireTarget=False):
	"""Return visible top-level running Windows programs, excluding NVDA and bare ApplicationFrameHost."""
	if os.name != "nt":
		return []
	try:
		user32, kernel32 = _createWin32Apis()
		EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
		user32.EnumWindows.argtypes = [EnumWindowsProc, ctypes.c_void_p]
		user32.EnumWindows.restype = ctypes.c_int
		seenApps = {}

		def onWindow(hwnd, _lparam):
			try:
				if not user32.IsWindowVisible(hwnd) or user32.GetWindowTextLengthW(hwnd) <= 0:
					return 1
				pid = ctypes.c_uint32(0)
				user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
				if not pid.value:
					return 1
				exePath = _executablePathForPid(kernel32, pid.value)
				if not exePath:
					return 1
				actualPid = pid.value
				if Path(exePath).stem.lower() == _HOST_FRAME_APP:
					childPid = _resolveUwpChildPid(user32, hwnd, pid.value)
					if not childPid:
						return 1
					actualPid = childPid
					exePath = _executablePathForPid(kernel32, childPid)
				launchTarget = exePath
				if actualPid != pid.value or _isStorePackagePath(exePath):
					launchTarget = _storeTargetForPid(kernel32, actualPid)
				if requireTarget and not launchTarget:
					return 1
				appName = _resolveNvdaAppName(actualPid, exePath)
				if not appName or appName in ("nvda", _HOST_FRAME_APP) or appName in seenApps:
					return 1
				fallbackStem = Path(exePath).stem if exePath else appName
				displayName = _friendlyWindowName(user32, hwnd, fallbackStem)
				seenApps[appName] = ProgramEntry(
					name=displayName,
					appName=appName,
					target=launchTarget,
					source="running",
				)
			except Exception as e:
				log.debugWarning("instantAccess: Skipped window during enumeration: %s", e)
			return 1

		user32.EnumWindows(EnumWindowsProc(onWindow), 0)
		return sorted(seenApps.values(), key=lambda entry: entry.name.lower())
	except Exception as e:
		log.debugWarning("instantAccess: Could not enumerate running programs: %s", e)
		return []


def _readAppPathEntry(winreg, rootKey, exeKeyName):
	try:
		with winreg.OpenKey(rootKey, exeKeyName) as appKey:
			rawTarget, _kind = winreg.QueryValueEx(appKey, "")
	except OSError:
		return None
	if not isinstance(rawTarget, str):
		return None
	target = os.path.expandvars(rawTarget.strip().strip('"'))
	if not target or not os.path.exists(target):
		return None
	stem = Path(target).stem or Path(exeKeyName).stem
	return ProgramEntry(name=stem, appName=stem.lower(), target=target, source="installed")


def _readAppPathsFromRegistry():
	try:
		import winreg
	except ImportError:
		return []
	entries = []
	subKeyPath = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
	for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
		try:
			with winreg.OpenKey(hive, subKeyPath) as rootKey:
				index = 0
				while True:
					try:
						exeKeyName = winreg.EnumKey(rootKey, index)
					except OSError:
						break
					index += 1
					entry = _readAppPathEntry(winreg, rootKey, exeKeyName)
					if entry is not None:
						entries.append(entry)
		except OSError:
			continue
	return entries


def _readStartMenuShortcuts():
	roots = [
		os.path.join(os.environ[var], "Microsoft", "Windows", "Start Menu", "Programs")
		for var in ("ProgramData", "APPDATA")
		if os.environ.get(var)
	]
	entries = []
	for root in roots:
		if not os.path.isdir(root):
			continue
		for dirPath, _dirNames, fileNames in os.walk(root):
			for fileName in fileNames:
				if not fileName.lower().endswith(".lnk"):
					continue
				stem = Path(fileName).stem
				if _SKIP_SHORTCUT_RE.search(stem):
					continue
				entries.append(
					ProgramEntry(
						name=stem,
						appName="",
						target=os.path.join(dirPath, fileName),
						source="installed",
					)
				)
	return entries


def _readStoreApps():
	"""Read Store apps from the Windows Apps folder, the only place that lists them with their names."""

	def readNamesAndIds(shell):
		items = shell.NameSpace("shell:AppsFolder").Items()
		return [(item.Name, item.Path) for item in map(items.Item, range(items.Count))]

	# Only packaged apps have an ID with "!"; the Start Menu already gives the others.
	return [
		ProgramEntry(name=name, appName="", target=_STORE_TARGET_PREFIX + appId, source="installed")
		for name, appId in _callWithComObject("Shell.Application", readNamesAndIds) or []
		if "!" in appId
	]


def listInstalledPrograms(includeShortcuts=True):
	"""Return installed programs from App Paths and, for launching, the Start Menu and the Store."""
	if os.name != "nt":
		return []
	byKey = {}
	for entry in _readAppPathsFromRegistry():
		if includeShortcuts and _isStorePackagePath(entry.target):
			continue
		byKey.setdefault(entry.appName, entry)
	if includeShortcuts:
		for entry in _readStoreApps() + _readStartMenuShortcuts():
			key = entry.name.lower()
			if key not in byKey:
				byKey[key] = entry
	return sorted(byKey.values(), key=lambda entry: entry.name.lower())


def listAvailablePrograms(includeShortcuts=True, requireTarget=False):
	"""Return running programs first, then installed programs without duplicates."""
	running = listRunningPrograms(requireTarget=requireTarget)
	runningApps = {entry.appName for entry in running if entry.appName}
	runningNames = {entry.name.lower() for entry in running}
	runningTargets = {entry.target.lower() for entry in running if entry.target}
	installed = [
		entry
		for entry in listInstalledPrograms(includeShortcuts=includeShortcuts)
		if not (entry.appName and entry.appName in runningApps)
		and entry.name.lower() not in runningNames
		and entry.target.lower() not in runningTargets
	]
	return running + installed


def matchesProgramQuery(entry, query):
	"""Return True when every word of *query* is in the name or app name.

	Paths are searched only for words that look like part of one, because a single letter
	is found in nearly every path.
	"""
	words = (query or "").strip().lower().split()
	if not words:
		return True
	names = f"{entry.name} {entry.appName}".lower()
	target = entry.target.lower()
	return all(word in names or (any(c in word for c in "\\:.") and word in target) for word in words)
