# -*- coding: utf-8 -*-
"""Send hotkeys and type text for instant Access.

Trimmed from boppreh/keyboard 0.13.5 (https://github.com/boppreh/keyboard), MIT License,
Copyright (c) 2016 BoppreH; the full notice is in LICENSE.txt in this folder. Only `send` and
`write` remain. The hooks, hotkeys, recording, word listeners and the key-state tracking that
depended on them were removed, because instant Access never listens to the keyboard. Local
changes: `write` accepts `cancel_event`, and `send` releases the keys it pressed if sending fails.
"""

import collections as _collections
from contextlib import contextmanager as _contextmanager, nullcontext as _nullcontext
import re as _re
import time as _time

try:
	import keyboardHandler as _keyboardHandler
except Exception:
	_keyboardHandler = None

from . import _winkeyboard as _os_keyboard
from ._canonical_names import normalize_name, sided_modifiers

# Exceeds NVDA's KeyboardInputGesture._INJECTION_WAIT_TIMEOUT (10ms) to give winInputHook
# extra headroom under CPU load before ignoreInjected resets to False.
_INJECTION_SETTLE_SECONDS = 0.02
# Characters typed under one settle time when no delay is set between them.
_TYPING_RUN_LENGTH = 20

_VK_RETURN = 0x0D
# How long Shift, Ctrl or Alt stays down around Enter. Some programs, such as Unigram up to
# 13.3, read the modifier when they handle Enter, not as it was when Enter was pressed; with
# the modifier already up, Shift+Enter sent the message.
_MODIFIED_ENTER_HOLD_SECONDS = 0.1


def _is_modified_enter(codes):
	return len(codes) > 1 and any(_is_list(code) and code[1] == _VK_RETURN for code in codes)


def _should_wait_for_hook():
	try:
		import config

		return bool(config.conf["keyboard"]["handleInjectedKeys"])
	except Exception:
		return False


@_contextmanager
def _ignore_nvda_injection():
	"""Wrap NVDA's ignoreInjection() safely so exceptions never leave ignoreInjected stuck True."""
	fn = getattr(_keyboardHandler, "ignoreInjection", None)
	if not callable(fn):
		yield
		return
	captured = None
	with fn():
		try:
			yield
		except BaseException as exc:
			captured = exc
		else:
			if _should_wait_for_hook():
				_time.sleep(_INJECTION_SETTLE_SECONDS)
	if captured is not None:
		raise captured


def wait_modifiers_released(timeout=0.35, cancel_event=None):
	fn = getattr(_os_keyboard, "wait_modifiers_released", None)
	if callable(fn):
		return fn(timeout=timeout, cancel_event=cancel_event)
	return True


def release_stuck_modifiers():
	fn = getattr(_os_keyboard, "release_stuck_modifiers", None)
	if callable(fn):
		with _ignore_nvda_injection():
			fn()


def suppress_modifier_menu():
	fn = getattr(_os_keyboard, "suppress_modifier_menu", None)
	if callable(fn):
		with _ignore_nvda_injection():
			fn()


def _is_number(x):
	return isinstance(x, int)


def _is_list(x):
	return isinstance(x, (list, tuple))


def _is_str(x):
	return isinstance(x, str)


def key_to_events(key, error_if_missing=True):
	"""
	Returns candidate key events for a key name, or the supplied raw scan code.
	"""
	if _is_number(key):
		return (key,)
	elif _is_list(key):
		return sum((key_to_events(i) for i in key), ())
	elif not _is_str(key):
		raise ValueError("Unexpected key type " + str(type(key)) + ", value (" + repr(key) + ")")

	normalized = normalize_name(key)
	if normalized in sided_modifiers:
		left_keys = key_to_events("left " + normalized, False)
		right_keys = key_to_events("right " + normalized, False)
		return left_keys + tuple(c for c in right_keys if c not in left_keys)

	try:
		# Put items in ordered dict to remove duplicates.
		t = tuple(
			_collections.OrderedDict((key, True) for key, modifier in _os_keyboard.map_name(normalized)),
		)
		e = None
	except (KeyError, ValueError) as exception:
		t = ()
		e = exception

	if not t and error_if_missing:
		raise ValueError("Key {} is not mapped to any known key.".format(repr(key)), e)
	else:
		return t


def parse_hotkey(hotkey):
	"""
	Parses a user-provided hotkey into nested tuples representing the
	parsed structure, with the bottom values being lists of candidate key events.
	Also accepts raw scan codes, which are then wrapped in the required
	number of nestings.

	Example:

	    parse_hotkey("alt+shift+a, alt+b, c")
	    #    Keys:    ^~^ ^~~~^ ^  ^~^ ^  ^
	    #    Steps:   ^~~~~~~~~~^  ^~~~^  ^

	    # ((alt_codes, shift_codes, a_codes), (alt_codes, b_codes), (c_codes,))
	"""
	if _is_number(hotkey) or len(hotkey) == 1:
		keys = key_to_events(hotkey)
		step = (keys,)
		steps = (step,)
		return steps
	elif _is_list(hotkey):
		if not any(map(_is_list, hotkey)):
			step = tuple(key_to_events(k) for k in hotkey)
			steps = (step,)
			return steps
		return hotkey

	steps = []
	for step in _re.split(r",\s?", hotkey):
		keys = _re.split(r"\s?\+\s?", step)
		steps.append(tuple(key_to_events(key) for key in keys))
	return tuple(steps)


def send(hotkey, do_press=True, do_release=True, through_nvda=False):
	"""
	Sends OS events that perform the given *hotkey* hotkey.

	- `hotkey` can be either a scan code (e.g. 57 for space), single key
	(e.g. 'space') or multi-key, multi-step hotkey (e.g. 'alt+F4, enter').
	- `do_press` if true then press events are sent. Defaults to True.
	- `do_release` if true then release events are sent. Defaults to True.
	- `through_nvda` if true then NVDA handles the keys as if the user pressed them, so
	browse mode keys work and caret movement is spoken. Defaults to False.

	Keys are released in the opposite order they were pressed. If sending fails,
	every key pressed so far is released before the error is raised.
	"""
	parsed = parse_hotkey(hotkey)
	send_step = getattr(_os_keyboard, "send_step", None)
	with _nullcontext() if through_nvda else _ignore_nvda_injection():
		if callable(send_step):
			for step in parsed:
				codes = [keys[0] for keys in step]
				if do_press and do_release and _is_modified_enter(codes):
					try:
						send_step(codes, do_release=False)
						_time.sleep(_MODIFIED_ENTER_HOLD_SECONDS)
					finally:
						send_step(codes, do_press=False)
				else:
					send_step(codes, do_press=do_press, do_release=do_release)
			return
		pressed = []
		try:
			for step in parsed:
				if do_press:
					for keys in step:
						_os_keyboard.press(keys[0])
						pressed.append(keys[0])
				if do_release:
					for keys in reversed(step):
						_os_keyboard.release(keys[0])
						if keys[0] in pressed:
							pressed.remove(keys[0])
		except Exception:
			for key in reversed(pressed):
				try:
					_os_keyboard.release(key)
				except Exception:
					pass
			raise


def write(text, delay=0, cancel_event=None, newline_hotkey="\n"):
	"""
	Types *text* as explicit Unicode input, one character at a time; line breaks and
	backspace are sent as keys. `delay` is the number of seconds between characters.

	Returns False when `cancel_event` is set before the text is complete, otherwise True.
	"""
	run_length = 1 if delay else _TYPING_RUN_LENGTH
	# The settle time after each character is part of the delay the user chose.
	pause = max(0, delay - (_INJECTION_SETTLE_SECONDS if _should_wait_for_hook() else 0))
	for run in _re.findall(rf"[\n\b]|[^\n\b]{{1,{run_length}}}", text):
		if cancel_event is not None and cancel_event.is_set():
			return False
		if run == "\n":
			send(newline_hotkey)
		elif run == "\b":
			send(run)
		else:
			with _ignore_nvda_injection():
				for letter in run:
					if cancel_event is not None and cancel_event.is_set():
						return False
					_os_keyboard.type_unicode(letter)
		if pause:
			if cancel_event is not None:
				if cancel_event.wait(pause):
					return False
			else:
				_time.sleep(pause)
	return True
