# Task: instantAccess 2026.8

The release is prepared on the local branch `release/2026.8` (PRs #27, #29, #30 and #31). Nothing is merged or published until the live tests pass.

Live tests, in this order, in portable NVDA 2026.2:

- [ ] 1. Install over 2026.7: old items are still there and run.
- [ ] 2. `NVDA+E`, then a key with no item: a message, and the mode stays open. `NVDA+E`, then `Alt+Tab` twice: the second one switches.
- [ ] 3. Browsing on, `NVDA+E`, then `Enter` before moving: "No item selected", and the mode stays open.
- [ ] 4. A punctuation shortcut set under Arabic works under English, and the other way round; `ö` set under German works there.
- [ ] 5. A shortcut that another item uses is refused at once.
- [ ] 6. Record `Windows` alone, `Win+E`, right Ctrl and a keypad key: Start does not open, and the names are right.
- [ ] 7. The "Copy the current line" example in a web page (browse mode) and in an editor.
- [ ] 8. Keystrokes with right Ctrl, right Alt and a keypad key reach the program (PR #26).
- [ ] 9. Paste a two-line snippet in Telegram, WhatsApp and Notepad: both lines stay. In a browser's search field they become one line.
- [ ] 10. Type a two-line snippet in Telegram: the message is not sent.
- [ ] 11. Paste several times in a row: Ctrl does not stay pressed, and the old clipboard text comes back.
- [ ] 12. A `{date}` snippet next to a word gets a space, and inside brackets it does not.
- [ ] 13. Select program: focus, filter, then open WhatsApp from it. Choose app fills a correct name.
- [ ] 14. Notepad from that list with `{file}` as its argument.
- [ ] 15. Program actions `ms-settings:sound` (opens) and a missing program (speaks the reason).
- [ ] 16. Two "keep open" snippets in a row get one space, and switching to another program closes the mode.
- [ ] 17. "Keep open" with Keystrokes and with an NVDA command: both work, and the mode is still open afterwards.
- [ ] 18. On the installed NVDA 2025.3.2 (32-bit): repeat 1, 4, 9, 13 and 17.

Third tester report (2026-12-25, Unigram 12.3.5): the default keys, removing NVDA+E, three lines in Telegram and duplicating an action passed. Retest the fixes on `fix/2026.8-tester-feedback`:

- [ ] Set shortcut: NVDA+E (after it is removed in Input gestures), NVDA+0 and Alt+G are accepted and run their items; Insert (once and twice quickly), Alt, and Ctrl+Shift+Alt alone are not taken; Win+E is taken and Start does not open; Escape cancels.
- [ ] Type a two-line text in a message box and in a text area in Thorium: the lines stay separate and nothing is sent. A one-line field, such as an address or sign-in field, turns them into spaces. Take the debug log line `line breaks (type) in`, and the name of the site and the field.
- [ ] Type a two-line text in a .py file in VS Code: two lines, and nothing runs.

Next release:

- [ ] Shorten the guide (asked for twice by the tester).
- [ ] Tester's ideas, for Kamal to decide: open duplicated websites in tabs or windows; a space before typed text when there is text before it.

Then: merge #27, #29, #30, #31 and `release/2026.8`, set the release date in both changelogs, tag `v2026.8`, and submit to the Add-on Store.

- [ ] zh_CN: 2026.8 adds new strings and changes the guide; ask Cary Rowen for an update.
- [ ] Later release: stop keystrokes and typing when the foreground program changes (idea from nvdaMacroManager; compare process, not window, because Shift+F10 opens a menu window).
