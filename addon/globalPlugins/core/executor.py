# -*- coding: utf-8 -*-

import addonHandler
import api
from logHandler import log
import os
import re
import subprocess
import time
import copy
import threading
from concurrent.futures import ThreadPoolExecutor
import ui
import webbrowser
import wx

from .constants import LEGACY_TEXT_SNIPPET_ACTION
from .nvda_commands import executeNvdaCommand
from .timing import parseDelay
from .placeholders import (
	actionNeedsCaretNeighbors,
	applyDateBoundarySpacing,
	captureContextSnapshot,
	findOnPath,
	formatSnippetForTarget,
	getCaretNeighbors,
	itemNeedsContext,
	substitutePlaceholders,
	validateItemContext,
)

addonHandler.initTranslation()

try:
	from . import keyboard
except Exception:
	keyboard = None



PASTE_SETTLE_SECONDS = 0.3
CLIPBOARD_RETRY_COUNT = 3
CLIPBOARD_RETRY_DELAY_SECONDS = 0.025
ERROR_FILE_NOT_FOUND = 2
ERROR_PATH_NOT_FOUND = 3
ERROR_ACCESS_DENIED = 5
ERROR_BAD_EXE_FORMAT = 193
ERROR_ELEVATION_REQUIRED = 740
ERROR_NO_ASSOCIATION = 1155
ERROR_CANCELLED = 1223
CONTEXT_TIMEOUT_SECONDS = 5
# Closing/attaching punctuation that should not get an automatic leading space when chaining snippets.
_NO_LEADING_SPACE_CHARS = frozenset(".,;:!?)]}،؛؟»”’")


def _isCancelled(cancelEvent):
	return cancelEvent is not None and cancelEvent.is_set()


def _wait(delay, cancelEvent=None):
	delay = parseDelay(delay)
	if cancelEvent is not None:
		return not cancelEvent.wait(delay)
	if delay:
		time.sleep(delay)
	return True


def _runOnGuiThread(func, *args, cancelEvent=None, timeout=CONTEXT_TIMEOUT_SECONDS):
	"""Execute *func* on the GUI thread and return its result, propagating any exception."""
	if wx.IsMainThread():
		return func(*args)
	done = threading.Event()
	outcome = []
	failure = []

	def invoke():
		try:
			outcome.append(func(*args))
		except Exception as exc:
			failure.append(exc)
		finally:
			done.set()

	wx.CallAfter(invoke)
	deadline = time.monotonic() + timeout
	while not done.wait(0.05):
		if _isCancelled(cancelEvent) or time.monotonic() >= deadline:
			raise TimeoutError("Timed out waiting for GUI thread")
	if failure:
		raise failure[0]
	return outcome[0]


def _captureContextOnMainThread(cancelEvent, item=None, timeout=CONTEXT_TIMEOUT_SECONDS):
	"""NVDA objects and COM belong to the main thread, so the worker waits for the snapshot."""
	done = threading.Event()
	snapshot = {}

	def capture():
		try:
			snapshot.update(captureContextSnapshot(item) if item is not None else captureContextSnapshot())
		finally:
			done.set()

	wx.CallAfter(capture)
	deadline = time.monotonic() + timeout
	while not done.wait(0.05):
		if _isCancelled(cancelEvent) or time.monotonic() >= deadline:
			break
	return snapshot


class _RunCancelWatcher:
	"""Combines shutdown cancel event and per-run cancel event into an Event-like object."""

	def __init__(self, shutdownEvent, runEvent):
		self.shutdownEvent = shutdownEvent
		self.runEvent = runEvent

	def is_set(self):
		return self.shutdownEvent.is_set() or self.runEvent.is_set()

	def wait(self, timeout=None):
		if timeout is None:
			while not self.is_set():
				time.sleep(0.01)
			return True
		end = time.monotonic() + timeout
		while time.monotonic() < end:
			if self.is_set():
				return True
			remaining = end - time.monotonic()
			if self.runEvent.wait(min(remaining, 0.05)) or self.shutdownEvent.is_set():
				return True
		return self.is_set()


class ExecutionQueue:
	"""Serialize complete items and action tests, with bounded, cancellable work."""

	def __init__(self):
		self.cancelEvent = threading.Event()
		self._runCancelEvent = threading.Event()
		self._slots = threading.BoundedSemaphore(32)
		self._lock = threading.RLock()
		self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="instantAccess")
		self._busyCount = 0
		self._pendingFutures = []

	def isBusy(self):
		with self._lock:
			return self._busyCount > 0

	def cancelCurrent(self):
		with self._lock:
			if self._busyCount == 0:
				return False
			self._runCancelEvent.set()
			pending = list(self._pendingFutures)
			self._pendingFutures.clear()
			for f in pending:
				f.cancel()
			self._runCancelEvent = threading.Event()
			return True

	def submit(self, item, preDelay=0, announce=True, chainState=None):
		with self._lock:
			if self.cancelEvent.is_set():
				return None
			if not self._slots.acquire(blocking=False):
				# Translators: Announced when too many items are queued to run.
				queueMessage(_("Too many items are waiting. Please try again later."))
				return None
			self._busyCount += 1
			runCancel = self._runCancelEvent
			try:
				future = self._executor.submit(
					self._run,
					copy.deepcopy(item),
					parseDelay(preDelay),
					announce,
					runCancel,
					chainState,
				)
			except Exception:
				self._busyCount -= 1
				self._slots.release()
				raise
			self._pendingFutures.append(future)
			future.add_done_callback(lambda f: self._onDone(f, runCancel))
			return future

	def _onDone(self, future, runCancel):
		with self._lock:
			self._busyCount = max(0, self._busyCount - 1)
			if future in self._pendingFutures:
				self._pendingFutures.remove(future)
		self._slots.release()
		if not future.cancelled():
			try:
				future.result()
			except Exception:
				log.exception("instantAccess: Item execution failed")
				if not self.cancelEvent.is_set() and not runCancel.is_set():
					# Translators: Announced when an item stopped because of an unexpected error.
					queueMessage(_("Error: Could not run the item"))

	def _run(self, item, preDelay, announce=True, runCancel=None, chainState=None):
		cancelEvent = (
			_RunCancelWatcher(self.cancelEvent, runCancel)
			if runCancel is not None
			else self.cancelEvent
		)
		if not _wait(preDelay, cancelEvent):
			return False
		context = _captureContextOnMainThread(cancelEvent, item=item) if itemNeedsContext(item) else {}
		if _isCancelled(cancelEvent):
			return False
		if announce and item.get("name"):
			queueMessage(item["name"])
		if chainState is not None:
			return executeInstantItem(item, cancelEvent, context=context, chainState=chainState)
		return executeInstantItem(item, cancelEvent, context=context)

	def shutdown(self):
		with self._lock:
			self.cancelEvent.set()
			self._runCancelEvent.set()
			self._executor.shutdown(wait=False, cancel_futures=True)


def _executeNvdaAction(commandId, cancelEvent=None, timeout=30):
	"""Wait in the worker until the actual queued script finishes, never in the UI."""
	completed = threading.Event()
	expired = threading.Event()
	result = [False]

	def isCancelled():
		return expired.is_set() or _isCancelled(cancelEvent)

	def onComplete(success):
		result[0] = bool(success)
		completed.set()

	def dispatch():
		if isCancelled():
			onComplete(False)
			return
		try:
			executeNvdaCommand(commandId, onComplete=onComplete, isCancelled=isCancelled)
		except Exception:
			log.exception("instantAccess: Could not dispatch NVDA command")
			onComplete(False)

	if wx.IsMainThread():
		# Item execution is a worker operation. Refuse to deadlock the main loop.
		log.error("instantAccess: NVDA command execution must be requested from the execution queue")
		return False
	wx.CallAfter(dispatch)
	deadline = time.monotonic() + timeout
	while not completed.wait(0.05):
		if isCancelled() or time.monotonic() >= deadline:
			expired.set()
			if not _isCancelled(cancelEvent):
				# Translators: Announced when an NVDA command action takes too long.
				queueMessage(_("Error: NVDA command did not finish in time"))
			# A timed-out command must not race subsequent actions, even in continue mode.
			raise TimeoutError("NVDA command did not finish in time")
	return result[0] and not isCancelled()


def expandPath(rawPath):
	"""Expand environment variables and user home directory in a path."""
	if not rawPath:
		return rawPath
	cleaned = rawPath.strip().strip("'\"")
	return os.path.expandvars(os.path.expanduser(cleaned))


def isShellTarget(path):
	"""True for virtual Windows shell targets (shell:... and custom URI schemes like ms-settings: or tel:)."""
	cleaned = (path or "").strip().strip("'\"")
	if not cleaned:
		return False
	if cleaned.lower().startswith("shell:"):
		return True
	# Reject bare host:port addresses (localhost:8080, example.com:8080/page) and Windows drive letters (C:\).
	if re.match(r"^(?:localhost|[^:/\\]+\.[^:/\\]+):\d+(?:/|$)", cleaned, re.IGNORECASE):
		return False
	return bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]+:", cleaned))


def _usesShellLaunch(path):
	return isShellTarget(path) or (path or "").lower().endswith((".lnk", ".appref-ms"))


def queueMessage(message):
	"""Queue a message to be displayed on the main thread."""
	if message:
		wx.CallAfter(ui.message, message)


def setClipboardText(text):
	"""Copy text to the clipboard on the GUI thread; retries only when called off the main thread."""
	attempts = 1 if wx.IsMainThread() else CLIPBOARD_RETRY_COUNT
	for attempt in range(attempts):
		try:
			if _runOnGuiThread(lambda: api.copyToClip(text, notify=False)):
				return True
		except Exception as e:
			if attempt == attempts - 1:
				log.error("instantAccess: Error setting clipboard text: %s", e)
				return False
		if attempt < attempts - 1:
			time.sleep(CLIPBOARD_RETRY_DELAY_SECONDS)
	return False


def suppressModifierMenu():
	"""Suppress Windows Start/system menu activation when capturing Alt or Win keys."""
	if keyboard is None:
		return
	try:
		keyboard.suppress_modifier_menu()
	except Exception as e:
		log.debugWarning("instantAccess: Could not suppress modifier menu: %s", e)


def _formatOsErrorReason(exc):
	"""Return a concise, spoken reason for a Windows or OS launch error."""
	winerror = getattr(exc, "winerror", None)
	# Translators: Short failure reason spoken when a path or target does not exist.
	notFoundReason = _("the path does not exist")
	reasons = {
		ERROR_FILE_NOT_FOUND: notFoundReason,
		ERROR_PATH_NOT_FOUND: notFoundReason,
		# Translators: Short failure reason spoken when Windows denies access.
		ERROR_ACCESS_DENIED: _("access denied"),
		# Translators: Short failure reason spoken when a program requires administrator rights.
		ERROR_ELEVATION_REQUIRED: _("administrator permission is required"),
		# Translators: Short failure reason spoken when no app is associated with a file type.
		ERROR_NO_ASSOCIATION: _("no application is associated with this file"),
		# Translators: Short failure reason spoken when a file is not a valid Windows program.
		ERROR_BAD_EXE_FORMAT: _("not a valid Windows application"),
	}
	if winerror in reasons:
		return reasons[winerror]
	if isinstance(exc, FileNotFoundError):
		return reasons[ERROR_FILE_NOT_FOUND]
	if isinstance(exc, PermissionError):
		return reasons[ERROR_ACCESS_DENIED]
	return (getattr(exc, "strerror", None) or str(exc) or "").strip()


def _queueLaunchError(baseMessage, exc=None):
	reason = _formatOsErrorReason(exc) if exc is not None else ""
	if reason:
		# Translators: Launch error message followed by the specific failure reason.
		queueMessage(_("{error}: {reason}").format(error=baseMessage, reason=reason))
	else:
		queueMessage(baseMessage)


def isValidKeystroke(keystroke):
	# The Keystrokes action skips lines that start with # as comments.
	if keyboard is None or keystroke.startswith("#"):
		return False
	try:
		keyboard.parse_hotkey(keystroke)
		return True
	except Exception:
		return False


def addRecordedKeystroke(lines, keystroke):
	"""Append a recorded key; a repeat of the last line becomes a count such as "down 3". Returns that line."""
	if lines:
		hotkey, count = _parseKeystrokeLine(lines[-1])
		if hotkey == keystroke:
			lines[-1] = f"{keystroke} {count + 1}"
			return lines[-1]
	lines.append(keystroke)
	return keystroke


def _getClipboardText():
	attempts = 1 if wx.IsMainThread() else CLIPBOARD_RETRY_COUNT
	for attempt in range(attempts):
		try:
			return _runOnGuiThread(api.getClipData)
		except Exception as e:
			if attempt == attempts - 1:
				# The clipboard holds no text, which is normal for an image or an empty clipboard.
				log.debugWarning("instantAccess: No clipboard text to restore: %s", e)
				return ""
			time.sleep(CLIPBOARD_RETRY_DELAY_SECONDS)
	return ""


def _executeTextSnippet(action, text, cancelEvent=None, newlineHotkey="\n"):
	"""Execute a text snippet action (paste, type, or copy). Returns True on success."""
	text = text or ""
	mode = (
		action.get("textAction", LEGACY_TEXT_SNIPPET_ACTION) or LEGACY_TEXT_SNIPPET_ACTION
	).strip().lower()
	try:
		typingDelay = parseDelay(action.get("typingDelay", 0.05))
	except (ValueError, TypeError):
		# Translators: Announced when a stored typing delay is invalid.
		queueMessage(_("Typing delay must be a valid number."))
		return False
	if _isCancelled(cancelEvent):
		return False
	if not text:
		# Translators: Announced when a text snippet action has no text.
		queueMessage(_("Error: Text snippet is empty"))
		return False

	if mode == "copy":
		if not setClipboardText(text):
			# Translators: Announced when the snippet text could not be copied to the clipboard.
			queueMessage(_("Error: Could not copy text snippet"))
			return False
		return True

	if mode == "paste":
		if keyboard is None:
			# Translators: Announced when simulated key presses are unavailable.
			queueMessage(_("Error: Keyboard library is not available"))
			return False
		previousText = _getClipboardText()
		if not setClipboardText(text):
			# Translators: Announced when the snippet text could not be copied before pasting.
			queueMessage(_("Error: Could not copy text snippet"))
			return False
		try:
			keyboard.wait_modifiers_released(cancel_event=cancelEvent)
			if _isCancelled(cancelEvent):
				return False
			try:
				keyboard.send("ctrl+v")
			finally:
				keyboard.release_stuck_modifiers()
			if previousText:
				# The target app reads the clipboard after the key press returns, even when cancelled.
				_wait(PASTE_SETTLE_SECONDS)
			return True
		except Exception as e:
			log.error("instantAccess: Error pasting text snippet: %s", e)
			# Translators: Announced when pasting a snippet failed.
			queueMessage(_("Error: Could not paste text snippet"))
			return False
		finally:
			if previousText and not setClipboardText(previousText):
				# Translators: Announced when the text copied before a paste could not be put back.
				queueMessage(_("Error: Could not restore the clipboard"))

	if keyboard is None:
		# Translators: Announced when simulated typing is unavailable.
		queueMessage(_("Error: Keyboard library is not available"))
		return False
	try:
		keyboard.wait_modifiers_released(cancel_event=cancelEvent)
		if _isCancelled(cancelEvent):
			return False
		return (
			keyboard.write(
				text, delay=typingDelay, cancel_event=cancelEvent, newline_hotkey=newlineHotkey
			)
			is not False
		)
	except Exception as e:
		log.error("instantAccess: Error typing text snippet: %s", e)
		# Translators: Announced when typing a snippet failed.
		queueMessage(_("Error: Could not type text snippet"))
		return False


def _parseKeystrokeLine(raw_line):
	"""Return (hotkey, repeat_count) from a single non-empty keystroke line.

	Trailing integer suffix sets the repeat count (must be >= 1).
	Unrecognised suffix is treated as part of the hotkey string, not as count.
	Examples:
	  'shift+f10'      -> ('shift+f10', 1)
	  'down 5'         -> ('down', 5)
	  'ctrl+alt+del 3' -> ('ctrl+alt+del', 3)
	  'alt+f4 abc'     -> ('alt+f4 abc', 1)
	"""
	parts = raw_line.rsplit(None, 1)
	if len(parts) == 2:
		try:
			count = int(parts[1])
			if count >= 1:
				return (parts[0].strip(), count)
		except ValueError:
			pass
	return (raw_line, 1)


def _sendKeystrokeSequence(keys_text, pressDelay, cancelEvent=None):
	"""Send each line in keys_text as a keyboard hotkey, repeating if a count suffix is given.

	Stops on the first send failure and notifies the user via NVDA speech.
	Caller is responsible for checking keyboard availability and empty input.
	Returns True on success, False on failure.
	"""
	pressDelay = parseDelay(pressDelay)
	keyboard.wait_modifiers_released(cancel_event=cancelEvent)
	lines = keys_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
	for raw_line in lines:
		line = raw_line.strip()
		if not line or line.startswith("#"):
			continue
		hotkey, count = _parseKeystrokeLine(line)
		for repeatIndex in range(count):
			if _isCancelled(cancelEvent):
				return False
			try:
				keyboard.send(hotkey, through_nvda=True)
			except Exception as e:
				log.error("instantAccess: Keystroke send failed for '%s': %s", hotkey, e)
				queueMessage(
					# Translators: Announced when a key press failed. {key} is the key name, for example ctrl+c.
					_("Error: Could not send keystroke: {key}").format(key=hotkey),
				)
				return False
			if not _wait(pressDelay, cancelEvent):
				return False
	return True


def _resolveTextSnippet(action, context=None, prependChainSpace=False):
	path = action.get("path", "")
	textAction = action.get("textAction", LEGACY_TEXT_SNIPPET_ACTION)
	snippet = substitutePlaceholders(path, context=context, getClipboardFn=_getClipboardText, encoding="raw")
	normalizedAction = (textAction or LEGACY_TEXT_SNIPPET_ACTION).strip().lower()
	if normalizedAction != "copy":
		snippet = applyDateBoundarySpacing(path, snippet, context=context)
	snippet, newlineHotkey = formatSnippetForTarget(
		snippet, context=context, textAction=normalizedAction
	)
	if (
		normalizedAction != "copy"
		and prependChainSpace
		and snippet
		and not snippet[0].isspace()
		and snippet[0] not in _NO_LEADING_SPACE_CHARS
	):
		snippet = " " + snippet
	return snippet, newlineHotkey, normalizedAction


def executeInstantAction(action, cancelEvent=None, context=None, prependChainSpace=False, chainTracker=None):
	"""Execute a single instant action based on its type. Returns True on success, False on failure.

	*action* is a dict with keys: type, path, arguments, textAction, typingDelay, pressDelay.
	"""
	if _isCancelled(cancelEvent):
		return False
	itemType = action.get("type", "")
	path = action.get("path", "")
	arguments = action.get("arguments", "")
	runAsAdmin = action.get("runAsAdmin", False)
	pressDelay = action.get("pressDelay", 0.05)

	if itemType == "Websites":
		rawUrl = (path or "").strip().strip("'\"")
		url = substitutePlaceholders(rawUrl, context=context, getClipboardFn=_getClipboardText, encoding="url")
		if not url:
			# Translators: Announced when a website action has no address.
			queueMessage(_("Error: URL is empty"))
			return False
		# A number after the colon is a port, as in localhost:8080, not a scheme such as ms-settings:.
		if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)", url):
			url = "https://" + url
		try:
			if webbrowser.open(url):
				return True
			# Translators: Announced when no browser could open the address.
			queueMessage(_("Error: Could not open the website: no web browser handled the address"))
			return False
		except Exception as e:
			log.error("instantAccess: Error opening website: %s", e)
			# Translators: Announced when opening an address raised an error.
			_queueLaunchError(_("Error: Could not open the website"), e)
			return False

	if itemType == "NvdaCommands":
		return _executeNvdaAction((path or "").strip(), cancelEvent)

	if itemType == "TextSnippets":
		snippet, newlineHotkey, normalizedAction = _resolveTextSnippet(
			action, context=context, prependChainSpace=prependChainSpace
		)
		succeeded = _executeTextSnippet(action, snippet, cancelEvent=cancelEvent, newlineHotkey=newlineHotkey)
		if succeeded and chainTracker is not None and normalizedAction != "copy" and snippet:
			chainTracker["lastText"] = snippet
		return succeeded

	if itemType == "Keystrokes":
		if keyboard is None:
			# Translators: Announced when simulated keystrokes are unavailable.
			queueMessage(_("Error: Keyboard library is not available"))
			return False
		keys_text = (path or "").strip()
		if not keys_text:
			# Translators: Announced when a keystrokes action has no keys.
			queueMessage(_("Error: Keystrokes field is empty"))
			return False
		return _sendKeystrokeSequence(keys_text, pressDelay, cancelEvent)

	rawTarget = (path or "").strip().strip("'\"")
	shellTarget = itemType == "Programs" and isShellTarget(rawTarget)
	resolvedPath = rawTarget if shellTarget else expandPath(path or "")
	if not resolvedPath:
		emptyMessages = {
			# Translators: Announced when a folder action has no path.
			"Folders": _("Error: Folder path is empty"),
			# Translators: Announced when a program action has no path.
			"Programs": _("Error: Program path is empty"),
		}
		# Translators: Announced when a file action has no path.
		queueMessage(emptyMessages.get(itemType, _("Error: File path is empty")))
		return False

	if itemType in ("Folders", "Files"):
		if not os.path.exists(resolvedPath):
			if itemType == "Folders":
				# Translators: Announced when the folder of an action does not exist.
				queueMessage(_("Error: Folder not found"))
			else:
				# Translators: Announced when the file of an action does not exist.
				queueMessage(_("Error: File not found"))
			return False
		try:
			os.startfile(resolvedPath)
			return True
		except Exception as e:
			log.error("instantAccess: Error opening %s: %s", itemType, e)
			if itemType == "Folders":
				# Translators: Announced when a folder could not be opened.
				base = _("Error: Could not open the folder")
			else:
				# Translators: Announced when a file could not be opened.
				base = _("Error: Could not open the file")
			_queueLaunchError(base, e)
			return False

	if itemType == "Programs":
		if shellTarget and runAsAdmin:
			# Translators: Announced when Run as administrator is enabled on a shell or Store app target.
			queueMessage(_("Error: Shell and Store app targets cannot be run as administrator"))
			return False
		if not shellTarget and not os.path.exists(resolvedPath):
			whichPath = findOnPath(resolvedPath)
			if whichPath:
				resolvedPath = whichPath
			else:
				# Translators: Announced when a program does not exist and is not on the PATH.
				queueMessage(_("Error: Program not found on disk or PATH"))
				return False
		try:
			rawArgs = (arguments or "").strip()
			argumentsText = substitutePlaceholders(
				rawArgs, context=context, getClipboardFn=_getClipboardText, encoding="argument"
			)
			usesShell = _usesShellLaunch(resolvedPath)
			# Preserve a .lnk shortcut's own configured working directory instead of forcing the Start Menu folder.
			workingDir = None if usesShell else (os.path.dirname(resolvedPath) or None)
			is_batch = resolvedPath.lower().endswith((".bat", ".cmd"))
			if runAsAdmin:
				os.startfile(resolvedPath, "runas", argumentsText, workingDir)
			elif usesShell:
				if argumentsText:
					os.startfile(resolvedPath, "open", argumentsText, None)
				else:
					os.startfile(resolvedPath)
			elif is_batch:
				# cmd.exe needs its own outer quoting; arguments remain a command-line string.
				systemRoot = os.environ.get("SystemRoot", os.environ.get("windir", r"C:\Windows"))
				interpreter = os.path.join(systemRoot, "System32", "cmd.exe")
				batchCommand = f'"{os.path.abspath(resolvedPath)}"'
				if argumentsText:
					batchCommand += " " + argumentsText
				commandLine = subprocess.list2cmdline([interpreter]) + f' /d /s /c "{batchCommand}"'
				subprocess.Popen(commandLine, cwd=workingDir)
			elif argumentsText:
				commandLine = subprocess.list2cmdline([resolvedPath]) + " " + argumentsText
				subprocess.Popen(commandLine, cwd=workingDir)
			else:
				subprocess.Popen([resolvedPath], cwd=workingDir)
			return True
		except Exception as e:
			if getattr(e, "winerror", None) == ERROR_CANCELLED:
				# Translators: Announced when the user declines the Windows administrator prompt.
				queueMessage(_("Cancelled"))
				return True
			log.error("instantAccess: Error starting program: %s", e)
			# Translators: Announced when a program failed to start.
			_queueLaunchError(_("Error: Could not start the program"), e)
			return False

	return False


def executeInstantItem(item, cancelEvent=None, context=None, chainState=None):
	"""Execute all actions within an instant item."""
	if not item:
		return False
	valid, errorMsg = validateItemContext(item, context=context)
	if not valid:
		if errorMsg:
			queueMessage(errorMsg)
		return False
	actions = item.get("actions", [])
	stopOnError = bool(item.get("stopOnError", True))
	try:
		interval = parseDelay(item.get("interval", 0.0))
	except (ValueError, TypeError):
		# Translators: Announced when the stored interval between actions is invalid.
		queueMessage(_("Interval must be a valid number."))
		return False
	prependChainSpace = bool(
		chainState and chainState.get("hasInserted") and not chainState.get("endedWithSpace")
	)
	chainTracker = {} if chainState is not None else None
	brokeChain = False
	allSucceeded = True
	try:
		for index, action in enumerate(actions):
			if _isCancelled(cancelEvent):
				return False
			actionType = action.get("type", "")
			isTextInsert = (
				actionType == "TextSnippets"
				and (
					action.get("textAction", LEGACY_TEXT_SNIPPET_ACTION) or LEGACY_TEXT_SNIPPET_ACTION
				).strip().lower()
				!= "copy"
			)
			try:
				if not _wait(action.get("delay", 0.0), cancelEvent):
					return False
				actionContext = context
				if index > 0 and actionNeedsCaretNeighbors(action):
					refreshed = dict(context or {})
					try:
						refreshed.update(_runOnGuiThread(getCaretNeighbors, cancelEvent=cancelEvent))
					except Exception:
						pass
					actionContext = refreshed
				if actionType == "TextSnippets":
					success = executeInstantAction(
						action,
						cancelEvent,
						context=actionContext,
						prependChainSpace=prependChainSpace and isTextInsert,
						chainTracker=chainTracker,
					)
				else:
					success = executeInstantAction(action, cancelEvent, context=actionContext)
			except TimeoutError:
				return False
			except Exception:
				log.exception("instantAccess: Action %d failed for item '%s'", index, item.get("name"))
				# Translators: Announced when an action raised an unexpected error.
				queueMessage(_("Error: Could not run the action"))
				success = False
			if isTextInsert:
				if success:
					prependChainSpace = False
					brokeChain = False
			elif actionType != "TextSnippets" and success:
				prependChainSpace = False
				brokeChain = True
				if chainTracker is not None:
					chainTracker.pop("lastText", None)
			allSucceeded = allSucceeded and success
			if not success and stopOnError:
				log.warning(
					"instantAccess: Action %d failed, stopping sequence for item '%s'",
					index,
					item.get("name"),
				)
				return False
			if index < len(actions) - 1 and interval > 0:
				if not _wait(interval, cancelEvent):
					return False
		return allSucceeded
	finally:
		if chainState is not None:
			lastText = chainTracker.get("lastText") if chainTracker else None
			if lastText:
				chainState["hasInserted"] = True
				chainState["endedWithSpace"] = lastText[-1].isspace()
			elif brokeChain:
				chainState["hasInserted"] = False
				chainState["endedWithSpace"] = False
