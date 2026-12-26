# Task: instantAccess 2026.8

The release is on the local branch `fix/2026.8-tester-feedback`, which holds `release/2026.8` and PRs #27, #29, #30 and #31. Nothing is merged or published until the live tests pass.

The tester confirmed, up to 2026-12-26 (Unigram 12.3.5, Thorium, Arabic keyboard): the default keys and removing them, NVDA, Alt and Windows shortcuts for items, recording keys, letters under the Arabic keyboard, dates, pasting, typed lines in Telegram and in a chat in Thorium, the program filter, and duplicating an action.

Live tests still open, the new features first:

- [ ] 1. "Keep open": two snippets in a row get one space, and switching to another program closes the mode.
- [ ] 2. "Keep open" with Keystrokes and with an NVDA command: both work, and the mode is still open afterwards.
- [ ] 3. Install over 2026.7: old items are still there and run.
- [ ] 4. `NVDA+E`, then a key with no item: a message, and the mode stays open. `NVDA+E`, then `Alt+Tab` twice: the second one switches.
- [ ] 5. A shortcut that another item uses is refused at once.
- [ ] 6. Select program: open WhatsApp from it, and Notepad with `{file}` as its argument.
- [ ] 7. Program actions `ms-settings:sound` (opens) and a missing program (speaks the reason).
- [ ] 8. A punctuation shortcut set under Arabic works under English, and the other way round.
- [ ] 9. The "Copy the current line" example in a web page (browse mode) and in an editor.
- [ ] 10. Keystrokes with right Ctrl, right Alt and a keypad key reach the program (PR #26).
- [ ] 11. Browsing on, `NVDA+E`, then `Enter` before moving: "No item selected", and the mode stays open.
- [ ] 12. Type a two-line text in a .py file in VS Code: two lines, and nothing runs. The tester has no VS Code.
- [ ] 13. On an NVDA older than 2026.1 (32-bit), if one is available: repeat 2, 3 and 8.

Next release:

- [ ] Shorten the guide (asked for twice by the tester).
- [ ] Tester's ideas, for Kamal to decide: open duplicated websites in tabs or windows; a space before typed text when there is text before it.

Then: merge #27, #29, #30, #31 and `release/2026.8`, set the release date in both changelogs, tag `v2026.8`, and submit to the Add-on Store.

- [ ] zh_CN: 2026.8 adds new strings and changes the guide; ask Cary Rowen for an update.
- [ ] Later release: stop keystrokes and typing when the foreground program changes (idea from nvdaMacroManager; compare process, not window, because Shift+F10 opens a menu window).
