# -*- coding: utf-8 -*-
"""Accessible picker dialog for choosing a running or installed program."""

import threading

import addonHandler
from gui import guiHelper
import wx

from .programs import listAvailablePrograms, matchesProgramQuery

addonHandler.initTranslation()


def formatProgramEntry(entry):
	"""Format a program entry for the picker list without repeating identical names."""
	distinctApp = bool(entry.appName and entry.appName != entry.name.lower())
	if entry.source == "running":
		if distinctApp:
			# Translators: Entry in the program picker for a running app whose window name differs from its process name.
			return _("{name} ({app}) - running").format(name=entry.name, app=entry.appName)
		# Translators: Entry in the program picker for a currently running app.
		return _("{name} - running").format(name=entry.name)
	if distinctApp:
		return f"{entry.name} ({entry.appName})"
	return entry.name


class ProgramPickerDialog(wx.Dialog):
	def __init__(self, parent, title, includeShortcuts=True, entries=None, requireTarget=False):
		super().__init__(
			parent,
			title=title,
			style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
		)
		self.includeShortcuts = includeShortcuts
		self.requireTarget = requireTarget
		self._isDestroyed = False
		self.allEntries = []
		self.filteredEntries = []
		self.selectedEntry = None

		mainSizer = wx.BoxSizer(wx.VERTICAL)
		sizerHelper = guiHelper.BoxSizerHelper(self, wx.VERTICAL)

		# Translators: Label of the filter field in the program picker dialog.
		self.filterCtrl = sizerHelper.addLabeledControl(_("&Filter:"), wx.TextCtrl)

		# Translators: Label of the list of running and installed programs.
		programsLabel = wx.StaticText(self, wx.ID_ANY, _("&Programs:"))
		sizerHelper.addItem(programsLabel)
		self.listBox = wx.ListBox(self, wx.ID_ANY, style=wx.LB_SINGLE)
		sizerHelper.addItem(self.listBox, flag=wx.EXPAND, proportion=1)

		buttonHelper = guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: OK button of the program picker dialog.
		self.okButton = buttonHelper.addButton(self, wx.ID_OK, _("&OK"))
		# Translators: Cancel button of the program picker dialog.
		buttonHelper.addButton(self, wx.ID_CANCEL, _("&Cancel"))
		self.okButton.SetDefault()

		mainSizer.Add(sizerHelper.sizer, 1, wx.ALL | wx.EXPAND, 10)
		mainSizer.Add(buttonHelper.sizer, 0, wx.ALL | wx.ALIGN_CENTER, 5)
		self.SetMinSize((480, 360))
		self.SetSizerAndFit(mainSizer)

		self.filterCtrl.Bind(wx.EVT_TEXT, self.onFilterChange)
		self.listBox.Bind(wx.EVT_LISTBOX_DCLICK, self.onSelect)
		self.okButton.Bind(wx.EVT_BUTTON, self.onSelect)
		self.Bind(wx.EVT_WINDOW_DESTROY, self.onDestroy)

		if entries is not None:
			self._onProgramsLoaded(list(entries))
		else:
			self._startBackgroundLoad()
		self.CentreOnScreen()

	def _startBackgroundLoad(self):
		self.filterCtrl.Enable(False)
		self.listBox.Enable(False)
		self.okButton.Enable(False)
		# Translators: Placeholder shown in the program picker while running and installed apps are collected.
		self.listBox.Set([_("Loading programs…")])
		threading.Thread(target=self._loadInBackground, daemon=True).start()

	def _loadInBackground(self):
		loaded = listAvailablePrograms(
			includeShortcuts=self.includeShortcuts,
			requireTarget=self.requireTarget,
		)
		wx.CallAfter(self._onProgramsLoaded, loaded)

	def _onProgramsLoaded(self, loaded):
		if self._isDestroyed:
			return
		self.allEntries = loaded
		self.filterCtrl.Enable(True)
		self.listBox.Enable(True)
		self._updateList()
		self.filterCtrl.SetFocus()

	def onDestroy(self, event):
		if event.GetEventObject() is self:
			self._isDestroyed = True
		event.Skip()

	def _updateList(self):
		query = self.filterCtrl.GetValue().strip()
		self.filteredEntries = [entry for entry in self.allEntries if matchesProgramQuery(entry, query)]
		if self.filteredEntries:
			self.listBox.Set([formatProgramEntry(entry) for entry in self.filteredEntries])
			self.listBox.SetSelection(0)
			self.okButton.Enable(True)
		else:
			if self.allEntries:
				# Translators: Shown in the program picker when no program matches the filter text.
				emptyLabel = _("No matching programs.")
			else:
				# Translators: Shown in the program picker when no programs were discovered.
				emptyLabel = _("No programs found.")
			self.listBox.Set([emptyLabel])
			self.okButton.Enable(False)

	def onFilterChange(self, event):
		self._updateList()

	def onSelect(self, event):
		selection = self.listBox.GetSelection()
		if selection != wx.NOT_FOUND and 0 <= selection < len(self.filteredEntries):
			self.selectedEntry = self.filteredEntries[selection]
			self.EndModal(wx.ID_OK)
